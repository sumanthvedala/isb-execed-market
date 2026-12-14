#!/usr/bin/env python3
"""Emails the weekly digest built by scripts/digest.py: the HTML as the body, the PDF attached.

Everything that identifies a mailbox comes from the environment (GitHub secrets), never
from the repository, which is public:
    SMTP_HOST, SMTP_PORT (587, STARTTLS; 465 for SSL), SMTP_USER, SMTP_PASSWORD
    MAIL_FROM   the sender shown (defaults to SMTP_USER)
    MAIL_TO     recipients, separated by commas
If any of these is missing it prints what is missing and exits without sending, so the
workflow still succeeds before the secrets are set.
"""
import os, pathlib, smtplib, ssl, sys
from email.message import EmailMessage

R = pathlib.Path(__file__).resolve().parent.parent
D = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else R / 'outputs' / 'digest'
need = ['SMTP_HOST', 'SMTP_USER', 'SMTP_PASSWORD', 'MAIL_TO']
missing = [k for k in need if not os.environ.get(k)]
if missing:
    print('digest not sent: missing ' + ', '.join(missing) + ' (add them as repository secrets)')
    sys.exit(0)

subject = (D / 'subject.txt').read_text(encoding='utf-8').strip()
to = [a.strip() for a in os.environ['MAIL_TO'].split(',') if a.strip()]
msg = EmailMessage()
msg['Subject'] = subject
msg['From'] = os.environ.get('MAIL_FROM') or os.environ['SMTP_USER']
msg['To'] = ', '.join(to)
msg.set_content(subject + '\n\nThe one-page digest is attached as a PDF; the same page is in this email for mail apps that show HTML.\n'
                'Dashboard: https://sumanthvedala.github.io/isb-execed-market/#/changes\n')
msg.add_alternative((D / 'digest.html').read_text(encoding='utf-8'), subtype='html')
msg.add_attachment((D / 'digest.pdf').read_bytes(), maintype='application', subtype='pdf',
                   filename='exec-ed-market-' + subject.split(':')[0].split(',')[-1].strip().replace(' ', '-').replace('–', 'to') + '.pdf')

host, port = os.environ['SMTP_HOST'], int(os.environ.get('SMTP_PORT') or 587)
ctx = ssl.create_default_context()
if port == 465:
    s = smtplib.SMTP_SSL(host, port, context=ctx, timeout=60)
else:
    s = smtplib.SMTP(host, port, timeout=60)
    s.starttls(context=ctx)
s.login(os.environ['SMTP_USER'], os.environ['SMTP_PASSWORD'])
s.send_message(msg)
s.quit()
print(f'digest sent to {len(to)} recipient(s): {subject}')
