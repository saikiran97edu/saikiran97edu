import requests
import json
import concurrent.futures
import re
import argparse
import html
import smtplib
import pandas as pd
from bson import json_util
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from requests.packages.urllib3.exceptions import InsecureRequestWarning
requests.packages.urllib3.disable_warnings(InsecureRequestWarning)

JITA_URL = "https://jita.eng.nutanix.com"
BASE_URL = "/api/v2"

missing_job_profiles = [["Component", "Jpnames"]]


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
        "paginate": False,
        "start": 0, "limit": 200
    }
    url = "https://jita.eng.nutanix.com/api/v2/tasks"
    return url, params


def email_generation():
    for row in range(len(missing_job_profiles)):
        for col in range(len(missing_job_profiles[row])):
            if missing_job_profiles[row][col] == []:
                missing_job_profiles[row][col] = ''

    if re.search(r'(^24h_master\|.*)', tag):
        for i in range(len(missing_job_profiles)):
            for j in range(len(missing_job_profiles[i])):
                cell = missing_job_profiles[i][j]
                if isinstance(cell, list) and len(cell) != 0:
                    link_values = []
                    for link in cell:
                        if isinstance(link, str) and '<a href=' in link:
                            url = link.split('=')[1].split('>')[0]
                            value = link.split('>')[1].split('<')[0]
                            link_values.append(f'<a href="{url}">{value}</a>')
                    if len(link_values) > 0:
                        td = '{}'.format(', '.join(link_values))
                        missing_job_profiles[i][j] = td

    df = pd.DataFrame(missing_job_profiles[1:], columns=missing_job_profiles[0])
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
                            Please find the missing Job Profile trigger for the tag -> {0}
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
    #recipient_emails = ['galaxy.kadiyala@nutanix.com','sandeep.kollipara@nutanix.com', 'pallavi.tammana@nutanix.com']
    recipient_emails = ['kranti.yadhati@nutanix.com', 'amit.singh@nutanix.com', 'narayan.rajaram@nutanix.com', 'krishna.raminen@nutanix.com', 'pingjin.wen@nutanix.com', 'shruthi.p@nutanix.com', 'santhosha.rajappa@nutanix.com', 'yuvraj.kamble@nutanix.com', 'pravin.salgond@nutanix.com', 'ashish.kumar@nutanix.com', 'srinivasan.subramani@nutanix.com', 'muthu.subramanian@nutanix.com', 'namita.gudaraddi@nutanix.com', 'karthik.aridevan@nutanix.com', 'karthik.subramaniam@nutanix.com', 'shreyas.bhagavathdev@nutanix.com', 'deepak.patil@nutanix.com', 'sreenivasulu.madhams@nutanix.com']
    cc_emails = ['pallavi.tammana@nutanix.com','galaxy.kadiyala@nutanix.com']
    bcc_emails = ['sandeep.kollipara@nutanix.com']
    msg = MIMEMultipart()
    msg['Subject'] = "Job profiles not triggered for tag " + tag
    msg['From'] = 'no-reply-automation-reports@nutanix.com'
    msg['To'] = ', '.join(recipient_emails)
    msg['Cc'] = ', '.join(cc_emails)
    msg['Bcc'] = ', '.join(bcc_emails)
    msg.attach(MIMEText(msg_body, 'html'))

    with smtplib.SMTP('drt-it-mailrelay-prod-1.corp.nutanix.com', 25) as smtp:
        #smtp.sendmail(msg['From'], msg['To'], msg.as_string())
        smtp.send_message(msg)
        smtp.close()


def list_job_profiles(branch, jp_prefix):
    """
    Args:
        branch: Branch Name
        jp_prefix: Job Prefix Name
        component: Component

    Returns: List of job profiles matching the Job Prefix and Component

    """
    result = []
    component = ['ahv', 'lcm', 'cdp', 'dr', 'prism', 'aiops', 'msp', 'nc2']
    #component = ['ahv']
    for comp in component:
        names = []
        jobprofile_url = f"{JITA_URL}{BASE_URL}/job_profiles"
        params = {
            "raw_query": json_util.dumps({
                # "name": {"$regex": "systest_ahv_{}_official.*".format(split_branch)},
                "name": {"$regex": f"{jp_prefix + comp}", "$options": "i"},
                # "name": {"$regex": "Poonam_patch_test"},
                # "name": {"$regex": "Regression_Acropolis_systest_ahv_master_official_pc_vm_maximum_master"},
                "git.branch": branch}),
            'start': 0,
            'limit': 200,
            "sort": ""
        }
        response = requests.get(url=jobprofile_url, params=params, verify=False)
        resp = json.loads(response.content)
        for jp_resp in resp['data']:
            result.append((comp, jp_resp['name']))
    return result

def schedule_jobs(aos_branch, jp_prefix, tag):
    jp_names = []
    components = ['ahv', 'lcm', 'cdp', 'dr', 'prism', 'aiops', 'msp', 'nc2']
    #components = ['ahv']
    def background_thread(component):
        print(component)
        url, params = list_schedule_jobs(aos_branch, jp_prefix, component, tag)
        response = requests.get(url=url, params=params, verify=False)
        resp = json.loads(response.content)
        print(f"Listing the JP's based on schedule history with tag {tag}")
        print(len(resp['data']))
        if len(resp['data']) != 0:
            for jp in resp['data']:
                jp_names.append(jp['label'].rsplit('-')[0])

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(components)) as executor:
        # Submit each payload to the thread pool
        futures = [executor.submit(background_thread, component) for component in components]

        # Wait for all the tasks to complete and get their results
        results = [future.result() for future in concurrent.futures.as_completed(futures)]

    return jp_names


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Creating multiple command line arguments')
    parser.add_argument('-jp', '--job_prefix', help='Enter Job Prefix, JP can be ^team_patch_master', required=True)
    parser.add_argument('-b', '--branch', help='Enter Branch Name', required=True)
    parser.add_argument('-t', '--tag', help='Enter Tag', required=True)
    parser.add_argument('-er', '--emailreport', type=bool, help='Pass true if you want to get report via email',
                        required=False)

    # parse the arguments
    args = parser.parse_args()

    # access the arguments
    # tag = args.tag
    branch = args.branch
    job_prefix = args.job_prefix
    email_report = args.emailreport
    tag = args.tag

    all_jp_result = list_job_profiles(branch, job_prefix)
    print("all_jp_result", all_jp_result)

    duplicates = [element for element in all_jp_result if all_jp_result.count(element) > 1]
    all_jp_result = [x for x in all_jp_result if x not in duplicates]

    schedule_jp_list = schedule_jobs(branch, job_prefix, tag)
    print("schedule_jp_list", schedule_jp_list)

    if duplicates:
        unique_elements = set(duplicates)
        if unique_elements:
            for comp, jpname in unique_elements:
                if duplicates.count(jpname) != schedule_jp_list.count(jpname):
                    count = schedule_jp_list.count(jpname) - duplicates.count(jpname)
                    for i in range(count):
                        missing_job_profiles.append([comp, jpname])

    if all_jp_result and schedule_jp_list:
        for comp,jpname in all_jp_result:
            if jpname not in schedule_jp_list:
                missing_job_profiles.append([comp, jpname])


    missing_job_profiles = sorted(missing_job_profiles, key=lambda x: (x[0], x[1]))
    print("missing_job_profiles", missing_job_profiles)
    if email_report:
        email_generation()
