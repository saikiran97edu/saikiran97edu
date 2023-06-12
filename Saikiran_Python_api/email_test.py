import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

msg_body = """
                <br>
                <br>
                <br>
                <br>
                <br>

                <br>
                <br>

                Cheers!
                <br>
                Sandeep.

                """

recipient_emails = ['attuluri.kumar@nutanix.com', 'sandeep.kollipara@nutanix.com',  'soundharya.yerasingu@nutanix.com']
msg = MIMEMultipart()
msg['Subject'] = "Test Email"
msg['From'] = 'sandeep.kollipara@nutanix.com'
msg['To'] = ', '.join(recipient_emails)
msg.attach(MIMEText(msg_body, 'html'))

with smtplib.SMTP('drt-it-mailrelay-prod-1.corp.nutanix.com', 25) as smtp:
    #smtp.sendmail(msg['From'], msg['To'], msg.as_string())
    smtp.send_message(msg)
    smtp.close()

