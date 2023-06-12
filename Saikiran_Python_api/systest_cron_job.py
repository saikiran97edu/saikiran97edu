from __future__ import division
import os
import threading
# from flask_mysqldb import MySQL, MySQLdb
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import Text
from flask.helpers import url_for
import requests, json, datetime, time
from bson import json_util
from base64 import b64decode
from requests.api import get
from requests.packages.urllib3.exceptions import InsecureRequestWarning
from werkzeug.utils import redirect
# from application import app
from flask import render_template, request, session, Response, stream_with_context
# from application.pool_data import NODE_POOL
from jira import JIRA
from requests.auth import HTTPDigestAuth
# from application.forms import LoginForm
from collections import defaultdict
from datetime import timezone, timedelta
from email.mime.text import MIMEText
from tabulate import tabulate
import concurrent.futures
import smtplib
import re
import argparse

JITA_USER = "svc.patch_testing"
JITA_PASSWORD = "GJgF1K!xnXP*M@86wzjm"
JITA_URL = "https://jita.eng.nutanix.com"
BASE_URL = "/api/v2"
JIRA_HOST = 'https://jira.nutanix.com'
JIRA_TOKEN = "NjM1ODkwMzA3MzgxOvMs5gZv/gooBz9824lMrPLZxWm+"
JIRA_USER = "svc.patch_at"
JIRA_PASSWORD = "@W4j2cPFLT*+#Em5abiB"


def list_schedule_jobs(branch, jp_prefix, component, tag):
    """
    List the schedule jobs for given job profile
    """
    """
        List job profile by prefix
        """

    split_branch = "master"
    params = {
        "raw_query": json_util.dumps({
            # "name": {"$regex": "systest_ahv_{}_official.*".format(split_branch)},
            "label": {"$regex": f"{jp_prefix + component}", "$options": "i"},
            # "name": {"$regex": "Poonam_patch_test"},
            # "name": {"$regex": "Regression_Acropolis_systest_ahv_master_official_pc_vm_maximum_master"},
            "branch": branch,
            "tester_tags": tag}),

        "only": "_id,name",
        "paginate": False,
        "start": 0, "limit": 200
    }
    url = "https://jita.eng.nutanix.com/api/v2/tasks"
    return url, params


def list_agave_test_result(sjids):
    """
    Get test case result by schedule jobs
    """
    payload = {"raw_query": {
        "agave_task_id": {
            "$in": sjids}},
        "only": "exception_summary,scheduler_logs,stage,status,test,test_log_url,AgaveTask",
        "start": 0, "limit": 200,
        "sort": "agave_task_id,status"
    }
    url = "https://jita.eng.nutanix.com/api/v2/reports/agave_test_results"
    return url, payload


def list_test_results(agave_result_id):
    url = f"https://jita.eng.nutanix.com/api/v2/test_results/{agave_result_id}"
    return url


def get_task_ids_for_tags(tags=None, task_id=None):
    # tags = tags.split(",")
    if type(task_id) == type(str()):
        result_link = "%s/results?task_ids=%s" % (JITA_URL, "".join(task_id)) + "&active_tab=1&merge_tests=false"
    elif type(task_id) == type(list()):
        result_link = "%s/results?task_ids=%s" % (JITA_URL, ",".join(task_id)) + "&active_tab=1&merge_tests=false"
    elif tags:
        resp = requests.get("%s/api/v2/tasks" % JITA_URL, params={
            "raw_query": json_util.dumps({
                "label": {"$regex": "^team_patch_master*", "$options": "i"},
                "tester_tags": {"$in": [tags]},
                "date_added": {"$gte": datetime.datetime.utcnow() - timedelta(days=30)}
            }),
            "only": "_id",
            "read_preference": 2,
            "limit": 1000
        },
                            verify=False)
        if not resp or not resp.ok:
            print("No valid response receieved from JITA. Please retry")
        data = resp.json()["data"]
        task_ids = map(lambda x: x["_id"]["$oid"], data)
        result_link = "%s/results?task_ids=%s" % (JITA_URL, ",".join(task_ids))
    return result_link


def execution(aos_branch, jp_prefix, tag, email_report=None, components=None):
    print("================================")
    print(aos_branch, jp_prefix, components, tag)
    data = []
    overall = ["", 0, 0, 0, 0, 0, 0, 0, 0, 0]
    data.append(overall)
    jp_passed = []
    get_job_profiles = []
    email_job_profiles = [
        ["Name", "Total", "Succeeded", 'Warning', 'Failed', 'Skipped', 'Running', 'Pending', 'Triage %', 'Bugs']]
    email_component_job_profiles = [
        ["Component", "Name", "Total", "Succeeded", 'Warning', 'Failed', 'Skipped', 'Running', 'Pending',
         'Triage %', 'Bugs']]
    task_ids = []
    err_msg = defaultdict(int)
    if aos_branch and jp_prefix and components and tag:
        # test_ids = request.form.getlist("mycheckbox")
        print("========CHECKbox")
        # print(test_ids)
        # start_date = datetime.datetime.utcnow() - datetime.timedelta(REG_CADENCE)
        start_date = datetime.datetime.utcnow()
        requests.packages.urllib3.disable_warnings(InsecureRequestWarning)
        if "," in components:
            components = components.split(",")
        else:
            components = [components]

        # for comp in components:
        def background_thread(comp):
            url, params = list_schedule_jobs(aos_branch, jp_prefix, comp, tag)
            response = requests.get(url=url, params=params, verify=False)
            print("====URL===")
            print(response.url)
            jps = json.loads(response.content)
            print("====RES Data")
            print(jps["data"])
            summary = [comp, len(jps['data']), 0, 0, 0, 0, 0, 0, 0, 0]
            for i, jp in enumerate(jps['data']):
                bug_ids = {}
                bug_info = []
                row = ["", comp, 0, 0, 0, 0, 0, 0, 0, 0]
                jpid = jp["_id"]
                sjid = None
                sjids = [jpid]
                task_ids = get_task_ids_for_tags(tag, task_id=jpid['$oid'])
                # url, payload = get_task_report(sjids)
                # response = requests.post(url=url, data=json_util.dumps(payload), verify=False)
                # task_reports = json.loads(response.content)
                test_result_count = defaultdict(int)
                # for report in task_reports['data']:
                #     for status, num in report["test_result_count"].items():
                #         test_result_count[status] += num
                #     jp['name'] = report['label'].rsplit('-')[0]

                url, payload = list_agave_test_result(sjids)
                response = requests.post(url=url, data=json_util.dumps(payload), verify=False)
                tc_results = json.loads(response.content)

                for tc_res in tc_results['data']:
                    if tc_res['status'] not in test_result_count:
                        test_result_count[tc_res['status']] = 1
                    else:
                        test_result_count[tc_res['status']] += 1

                jp['name'] = tc_res['AgaveTask']['label'].rsplit('-')[0]

                if test_result_count["Total"] > 0 and test_result_count["Total"] == \
                        test_result_count["Succeeded"]:
                    jp_passed.append(jp["name"])
                test_result_count = defaultdict(int)
                test_result_count["Total"] = len(tc_results['data'])
                for result in tc_results['data']:
                    test_result_count[result["status"]] += 1
                    if result.get("exception_summary"):
                        err_msg[result["exception_summary"][:100].replace("\n", " ")] += 1

                row[2] = test_result_count["Total"]
                row[3] = test_result_count["Succeeded"]
                row[4] = test_result_count["Warning"]
                row[5] = test_result_count["Failed"]
                row[6] = test_result_count["Skipped"]
                row[7] = test_result_count["Running"]
                row[8] = test_result_count["Pending"]
                # if row[2] != 0:
                #     row[9] = (row[3] + row[4]) * 100 // row[2]
                # for i in range(2, 9):
                #     summary[i] += row[i]
                # if summary[2] != 0:
                #     summary[9] = (summary[3] + summary[4]) * 100 // summary[2]

                global percentage
                percentage = ""
                total_test_to_be_triaged = 0
                total_triaged_tests = 0
                tc_results = tc_results["data"]

                for tc_result in tc_results:
                    resp = []
                    if tc_result["status"] in ["Skipped", "Failed", "Warning"]:
                        total_test_to_be_triaged += 1
                        url = list_test_results(tc_result['_id']['$oid'])
                        response = requests.get(url=url, verify=False)
                        test_results = json.loads(response.content)

                        if "jira_tickets" in list(test_results["data"].keys()):
                            for jt in test_results["data"]["jira_tickets"]:
                                print(jt, "bugs----sandeep")
                                if jt not in bug_ids:
                                    bug_ids[jt] = 1
                                else:
                                    bug_ids[jt] += 1

                        for item in ["comments", "jira_tickets"]:
                            if item in list(test_results["data"].keys()) and len(test_results['data'][item]) != 0:
                                resp.append(True)
                        if any(resp):
                            total_triaged_tests += 1
                print("total_test_to_be_triaged", total_test_to_be_triaged)
                print("triaged tests", total_triaged_tests)
                if total_test_to_be_triaged:
                    percentage = total_triaged_tests * 100 // total_test_to_be_triaged

                bug_res = {}
                jira_base_url = "https://jira.nutanix.com/browse/"
                print(bug_ids, "bug ids-----")
                if bug_ids:
                    for bug_id, count in bug_ids.items():
                        if not re.search(r'(^24h_master\|.*)', tag):
                            bug_info.append(bug_id)
                        if count >= 5:
                            if re.search(r'(^24h_master\|.*)', tag):
                                bug_info.append('<a href=' + jira_base_url + bug_id + '>' + bug_id + '</a>')
                            bug_res[jira_base_url + bug_id] = bug_id
                            bug_res[bug_id + 'count'] = count
                    print(bug_res, "bug response")

                get_job_profiles.append({
                    "name": (task_ids, jp["name"]),
                    "total": row[2],
                    "succeeded": row[3],
                    "warning": row[4],
                    "failed": row[5],
                    "skipped": row[6],
                    "running": row[7],
                    "pending": row[8],
                    "triage percentage": percentage,
                    "bug": bug_res
                })
                data.append(row)
                total_test_to_be_triaged = 0
                total_triaged_tests = 0
                jp['name'] = '<a href=' + task_ids + '>' + jp['name'] + '</a>'

                if not re.search(r'(^24h_master\|.*)', tag) and len(bug_info) != 0:
                    jql = '?jql=key%20in%20({})'.format('%2C'.join(bug_info))
                    url = "https://jira.nutanix.com/browse/{0}{1}".format(bug_info[0], jql)
                    bug_info = '<a href=' + url + '>' + str(len(bug_info)) + '</a>'

                email_component_job_profiles.append(
                    [comp, jp["name"], row[2], row[3], row[4], row[5], row[6], row[7], row[8], percentage,
                     bug_info])

                percentage = ""

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(components)) as executor:
            # Submit each payload to the thread pool
            futures = [executor.submit(background_thread, component) for component in components]
            # Wait for all the tasks to complete and get their results
            results = [future.result() for future in concurrent.futures.as_completed(futures)]

        if email_report:
            from email.mime.text import MIMEText
            from email.mime.multipart import MIMEMultipart
            import html
            import smtplib
            import pandas as pd

            email_component_job_profiles = sorted(email_component_job_profiles, key=lambda x: x[0])

            for row in range(len(email_component_job_profiles)):
                for col in range(len(email_component_job_profiles[row])):
                    if email_component_job_profiles[row][col] == []:
                        email_component_job_profiles[row][col] = ''

            if re.search(r'(^24h_master\|.*)', tag):
                for i in range(len(email_component_job_profiles)):
                    for j in range(len(email_component_job_profiles[i])):
                        cell = email_component_job_profiles[i][j]
                        if isinstance(cell, list) and len(cell) != 0:
                            link_values = []
                            for link in cell:
                                if isinstance(link, str) and '<a href=' in link:
                                    url = link.split('=')[1].split('>')[0]
                                    value = link.split('>')[1].split('<')[0]
                                    link_values.append(f'<a href="{url}">{value}</a>')
                            if len(link_values) > 0:
                                td = '{}'.format(', '.join(link_values))
                                email_component_job_profiles[i][j] = td

            df = pd.DataFrame(email_component_job_profiles[1:], columns=email_component_job_profiles[0])
            df.to_csv('table_data.csv', index=False)

            df = pd.read_csv("table_data.csv")
            df.fillna('', inplace=True)

            groups = df.groupby('Component')

            msg_body = """
                        Hello all,  
                        <br>
                        <br>
                        <br>
                        Please find the consolidated JP level attached report for the following components:
                        <br>
                        <br>
                    """

            for component, component_df in groups:

                # generate the HTML table for the current component
                html_body = component_df.to_html(index=False)
                html_table = html.unescape(html_body)

                msg_body += """
                    <h2>{}</h2>
                    {}
                    <br>
                    <br>
                """.format(component, html_table)

            msg_body += """
                            <br>
                            <br>
                            Cheers!
                            <br>
                            Patchline Team.

                        """

            #recipient_emails = ['sandeep.kollipara@nutanix.com', 'galaxy.kadiyala@nutanix.com', 'pallavi.tammana@nutanix.com']
            recipient_emails = ['kranti.yadhati@nutanix.com', 'amit.singh@nutanix.com', 'narayan.rajaram@nutanix.com', 'krishna.raminen@nutanix.com', 'pingjin.wen@nutanix.com', 'shruthi.p@nutanix.com', 'santhosha.rajappa@nutanix.com', 'yuvraj.kamble@nutanix.com', 'pravin.salgond@nutanix.com', 'ashish.kumar@nutanix.com', 'srinivasan.subramani@nutanix.com', 'muthu.subramanian@nutanix.com', 'namita.gudaraddi@nutanix.com', 'karthik.aridevan@nutanix.com', 'karthik.subramaniam@nutanix.com', 'shreyas.bhagavathdev@nutanix.com', 'deepak.patil@nutanix.com', 'sreenivasulu.madhams@nutanix.com', 'systest72h_stakeholders@nutanix.com']
            cc_emails = ['pallavi.tammana@nutanix.com','galaxy.kadiyala@nutanix.com']
            bcc_emails = ['sandeep.kollipara@nutanix.com']
            msg = MIMEMultipart()
            msg['Subject'] = tag + " Report"
            msg['From'] = 'no-reply-automation-reports@nutanix.com'
            msg['To'] = ', '.join(recipient_emails)
            msg['Cc'] = ', '.join(cc_emails)
            msg['Bcc'] = ', '.join(bcc_emails)
            msg.attach(MIMEText(msg_body, 'html'))

            with smtplib.SMTP('drt-it-mailrelay-prod-1.corp.nutanix.com', 25) as smtp:
                # smtp.sendmail(msg['From'], msg['To'], msg.as_string())
                smtp.send_message(msg)
                smtp.close()

        task_ids = get_task_ids_for_tags(tag)

    if aos_branch and jp_prefix and tag and not components:
        # start_date = datetime.datetime.utcnow() - datetime.timedelta(REG_CADENCE)
        # start_date = datetime.datetime.utcnow()
        requests.packages.urllib3.disable_warnings(InsecureRequestWarning)
        components = ["ahv", "dr", "prism", "lcm", "cdp", "msp", "aiops", "nc2"]

        # components = ['ahv']
        # components = ["prism"]
        # if "," in components:
        #     components = components.split(",")
        # else:
        # components = [components]
        def background_task(comp):
            # print("comp ---------------------", comp)
            row = ["", comp, 0, 0, 0, 0, 0, 0, 0, 0]
            total_test_to_be_triaged = 0
            total_triaged_tests = 0
            percentage = ""
            task_ids = []
            bug_ids = {}
            bug_info = []
            url, params = list_schedule_jobs(aos_branch, jp_prefix, comp, tag)
            response = requests.get(url=url, params=params, verify=False)
            print("====URL===")
            print(response.url)
            jps = json.loads(response.content)
            print("====RES Data")
            print(jps["data"])
            summary = [comp, len(jps['data']), 0, 0, 0, 0, 0, 0, 0, 0]
            for i, jp in enumerate(jps['data']):
                jpid = jp["_id"]
                sjid = None
                sjids = [jpid]
                task_ids.append(jpid['$oid'])
                # url, payload = get_task_report(sjids)
                # response = requests.post(url=url, data=json_util.dumps(payload), verify=False)
                # task_reports = json.loads(response.content)
                test_result_count = defaultdict(int)
                # for report in task_reports['data']:
                #     for status, num in report["test_result_count"].items():
                #         test_result_count[status] += num

                url, payload = list_agave_test_result(sjids)
                response = requests.post(url=url, data=json_util.dumps(payload), verify=False)
                tc_results = json.loads(response.content)

                for tc_res in tc_results['data']:
                    if tc_res['status'] not in test_result_count:
                        test_result_count[tc_res['status']] = 1
                    else:
                        test_result_count[tc_res['status']] += 1
                jp['name'] = tc_res['AgaveTask']['label'].rsplit('-')[0]

                if test_result_count["Total"] > 0 and test_result_count["Total"] == \
                        test_result_count["Succeeded"]:
                    jp_passed.append(jp["name"])
                test_result_count = defaultdict(int)
                test_result_count["Total"] = len(tc_results['data'])

                for result in tc_results['data']:
                    test_result_count[result["status"]] += 1
                    if result.get("exception_summary"):
                        err_msg[result["exception_summary"][:100].replace("\n", " ")] += 1
                # print(task_reports["data"], sjids)
                row[2] += test_result_count["Total"]
                row[3] += test_result_count["Succeeded"]
                row[4] += test_result_count["Warning"]
                row[5] += test_result_count["Failed"]
                row[6] += test_result_count["Skipped"]
                row[7] += test_result_count["Running"]
                row[8] += test_result_count["Pending"]
                print(comp, row)
                # if row[2] != 0:
                #     row[9] = (row[3] + row[4]) * 100 // row[2]
                # for i in range(2, 9):
                #     summary[i] += row[i]
                # if summary[2] != 0:
                #     summary[9] = (summary[3] + summary[4]) * 100 // summary[2]

                tc_results = tc_results["data"]

                for tc_result in tc_results:
                    resp = []
                    if tc_result["status"] in ["Skipped", "Failed", "Warning"]:
                        total_test_to_be_triaged += 1
                        url = list_test_results(tc_result['_id']['$oid'])
                        response = requests.get(url=url, verify=False)
                        test_results = json.loads(response.content)

                        if "jira_tickets" in list(test_results["data"].keys()):
                            for jt in test_results["data"]["jira_tickets"]:

                                if jt not in bug_ids:
                                    bug_ids[jt] = 1
                                else:
                                    bug_ids[jt] += 1

                        for item in ["comments", "jira_tickets"]:
                            if item in list(test_results["data"].keys()) and len(
                                    test_results['data'][item]) != 0:
                                resp.append(True)

                        if any(resp):
                            total_triaged_tests += 1
                print("total_test_to_be_triaged", total_test_to_be_triaged)
                print("triaged tests", total_triaged_tests)
            if total_test_to_be_triaged:
                percentage = total_triaged_tests * 100 // total_test_to_be_triaged

            tasks = get_task_ids_for_tags(tag, task_id=task_ids)

            bug_res = {}
            jira_base_url = "https://jira.nutanix.com/browse/"
            print(bug_ids, "bug ids-----")

            if bug_ids:
                for bug_id, count in bug_ids.items():
                    if not re.search(r'(^24h_master\|.*)', tag):
                        bug_info.append(bug_id)
                    if count >= 5:
                        if re.search(r'(^24h_master\|.*)', tag):
                            bug_info.append('<a href=' + jira_base_url + bug_id + '>' + bug_id + '</a>')
                        bug_res[jira_base_url + bug_id] = bug_id
                        bug_res[bug_id + 'count'] = count
            print(bug_res, "bug response")

            get_job_profiles.append({
                "name": (tasks, comp),
                "total": row[2],
                "succeeded": row[3],
                "warning": row[4],
                "failed": row[5],
                "skipped": row[6],
                "running": row[7],
                "pending": row[8],
                "triage percentage": percentage,
                "bug": bug_res
            })

            comp = '<a href=' + tasks + '>' + comp + '</a>'
            if not re.search(r'(^24h_master\|.*)', tag) and len(bug_info) != 0:
                jql = '?jql=key%20in%20({})'.format('%2C'.join(bug_info))
                url = "https://jira.nutanix.com/browse/{0}{1}".format(bug_info[0], jql)
                bug_info = '<a href=' + url + '>' + str(len(bug_info)) + '</a>'

            email_job_profiles.append(
                [comp, row[2], row[3], row[4], row[5], row[6], row[7], row[8], percentage, bug_info])

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(components)) as executor:
            # Submit each payload to the thread pool
            futures = [executor.submit(background_task, component) for component in components]

            # Wait for all the tasks to complete and get their results
            results = [future.result() for future in concurrent.futures.as_completed(futures)]

        if email_report:
            from email.mime.text import MIMEText
            from email.mime.multipart import MIMEMultipart
            import html
            import smtplib
            import pandas as pd

            for row in range(len(email_job_profiles)):
                for col in range(len(email_job_profiles[row])):
                    if email_job_profiles[row][col] == []:
                        email_job_profiles[row][col] = ''

            if re.search(r'(^24h_master\|.*)', tag):
                for i in range(len(email_job_profiles)):
                    for j in range(len(email_job_profiles[i])):
                        cell = email_job_profiles[i][j]
                        if isinstance(cell, list) and len(cell) != 0:
                            link_values = []
                            for link in cell:
                                if isinstance(link, str) and '<a href=' in link:
                                    url = link.split('=')[1].split('>')[0]
                                    value = link.split('>')[1].split('<')[0]
                                    link_values.append(f'<a href="{url}">{value}</a>')
                            if len(link_values) > 0:
                                td = '{}'.format(', '.join(link_values))
                                email_job_profiles[i][j] = td

            df = pd.DataFrame(email_job_profiles[1:], columns=email_job_profiles[0])
            df.to_csv('table_data.csv', index=False)

            df = pd.read_csv("table_data.csv")
            df.fillna('', inplace=True)

            html_body = df.to_html(index=False)
            html_table = html.unescape(html_body)

            msg_body = """
                Hello all,  
                <br>
                <br>
                <br>
                Please find the component level attached report for tag -> {0}
                <br>
                <br>
                <br>
                {1}

                <br>
                <br>

                Cheers!
                <br>
                Patchline Team.

                """.format(tag, html_table)

            #recipient_emails = ['sandeep.kollipara@nutanix.com', 'galaxy.kadiyala@nutanix.com', 'pallavi.tammana@nutanix.com']
            recipient_emails = ['kranti.yadhati@nutanix.com', 'amit.singh@nutanix.com', 'narayan.rajaram@nutanix.com', 'krishna.raminen@nutanix.com', 'pingjin.wen@nutanix.com', 'shruthi.p@nutanix.com', 'santhosha.rajappa@nutanix.com', 'yuvraj.kamble@nutanix.com', 'pravin.salgond@nutanix.com', 'ashish.kumar@nutanix.com', 'srinivasan.subramani@nutanix.com', 'muthu.subramanian@nutanix.com', 'namita.gudaraddi@nutanix.com', 'karthik.aridevan@nutanix.com', 'karthik.subramaniam@nutanix.com', 'shreyas.bhagavathdev@nutanix.com', 'deepak.patil@nutanix.com', 'sreenivasulu.madhams@nutanix.com', 'systest72h_stakeholders@nutanix.com']
            cc_emails = ['pallavi.tammana@nutanix.com','galaxy.kadiyala@nutanix.com']
            bcc_emails = ['sandeep.kollipara@nutanix.com']
            msg = MIMEMultipart()
            msg['Subject'] = tag + " Report"
            msg['From'] = 'no-reply-automation-reports@nutanix.com'
            msg['To'] = ', '.join(recipient_emails)
            msg['Cc'] = ', '.join(cc_emails)
            msg['Bcc'] = ', '.join(bcc_emails)
            msg.attach(MIMEText(msg_body, 'html'))

            with smtplib.SMTP('drt-it-mailrelay-prod-1.corp.nutanix.com', 25) as smtp:
                # smtp.sendmail(msg['From'], msg['To'], msg.as_string())
                smtp.send_message(msg)
                smtp.close()


if __name__ == "__main__":
    # create an instance of ArgumentParser
    parser = argparse.ArgumentParser(description='Creating multiple command line arguments')
    parser.add_argument('-jp', '--job_prefix', help='Enter Job Prefix, JP can be ^team_patch_master', required=True)
    parser.add_argument('-b', '--branch', help='Enter Branch Name', required=True)
    parser.add_argument('-c', '--component', help='Enter Component', required=False)
    parser.add_argument('-t', '--tag', help='Enter Tag', required=True)
    parser.add_argument('-er', '--emailreport', type=bool, help='Pass true if you want to get report via email',
                        required=False)

    # parse the arguments
    args = parser.parse_args()

    # access the arguments
    # tag = args.tag
    branch = args.branch
    job_prefix = args.job_prefix
    component = args.component
    email_report = args.emailreport
    tag = args.tag

    execution(branch, job_prefix, tag, email_report=email_report, components=component)
