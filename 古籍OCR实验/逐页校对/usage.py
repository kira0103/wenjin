import json,subprocess,shutil
def rates():
 msgs=[dict(id=1,method='initialize',params={'clientInfo':{'name':'hebi_progress','title':'Hebi local usage','version':'1.0'},'capabilities':None}),dict(method='initialized'),dict(id=2,method='account/rateLimits/read',params=None)]
 with subprocess.Popen([shutil.which('codex.exe'),'app-server'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as p:
  try:
   for m in msgs:
    p.stdin.write((json.dumps(m)+'\n').encode());p.stdin.flush()
    if 'id' not in m:continue
    for s in p.stdout:
     q=json.loads(s)
     if q.get("id")==m['id']:break
   d=q.get('result',{}).get('rateLimits',{})
   return {u:d.get(u) for u in ('primary','secondary','rateLimitReachedType','planType')}
  finally:
   p.stdin.close()
   if p.poll() is None:p.terminate()

if __name__=='__main__':print(rates())
