"""Pin the line's username/password via the Ravx module's own client actions.

Why: the shop terminates the old line whenever a new trial is ordered, so the random
8-digit credentials change on every refresh. These two POSTs (customAction=update_user and
customAction=update_pass) rename the line in place, so one fixed login can survive refreshes.
Run: python pin_creds.py <serviceid> <username> <password>
"""
import importlib.util
import re
import sys

spec = importlib.util.spec_from_file_location("r", "refresh.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

sid = sys.argv[1] if len(sys.argv) > 1 else "451"
new_user = sys.argv[2] if len(sys.argv) > 2 else "samtv"
new_pass = sys.argv[3] if len(sys.argv) > 3 else "kytv2027"

assert m.login(), "login failed"
page = m.fetch(m.HOST, f"/clientarea.php?action=productdetails&id={sid}")
tok = (re.search(r'name="token"\s+value="([^"]+)"', page) or [None, ""])[1]
print("token:", tok[:10], "| service:", sid)

for action, field, value in (("update_user", "user_name", new_user),
                              ("update_pass", "pass_word", new_pass)):
    m.fetch(m.HOST, f"/clientarea.php?action=productdetails&id={sid}",
            {"token": tok, "customAction": action, "serviceid": sid, field: value})
    print("posted", action, "->", value)

check = m.fetch(m.HOST, f"/clientarea.php?action=productdetails&id={sid}")
u = re.search(r'id="iptv_username"[^>]*value="([^"]*)"', check)
p = re.search(r'id="iptv_password"[^>]*value="([^"]*)"', check)
print("line now shows:", u.group(1) if u else None, "/", p.group(1) if p else None)
