import os, sqlite3, json, time, math, secrets, hashlib, hmac, re, threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
ROOT=Path(__file__).resolve().parent
DB=os.environ.get('FIELDPRO_DB',str(ROOT/'fieldpro.sqlite3'))
PKT=timezone(timedelta(hours=5)); SHIFT=12*3600; STOP=1800; OFFLINE=90

def db():
 c=sqlite3.connect(DB,timeout=15); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c

def pw(s,salt=None):
 salt=salt or secrets.token_hex(16); return salt+':'+hashlib.pbkdf2_hmac('sha256',s.encode(),salt.encode(),200000).hex()
def verify(s,h): return hmac.compare_digest(pw(s,h.split(':')[0]),h)
def now(): return int(time.time())
def day(t=None): return datetime.fromtimestamp(t or now(),PKT).date().isoformat()
def dist(a,b,c,d):
 p,q=math.radians(a),math.radians(c); x=math.sin((q-p)/2)**2+math.cos(p)*math.cos(q)*math.sin(math.radians(d-b)/2)**2; return 12742000*math.asin(min(1,math.sqrt(x)))
def money(x):
 try:
  v=Decimal(str(x)); assert v.is_finite() and 0<=v<=100000000 and v==v.quantize(Decimal('.01')); return int(v*100)
 except (InvalidOperation,AssertionError,ValueError,TypeError): raise ValueError('Invalid amount (PKR)')
def clean(s,n=100): return str(s or '').strip()[:n]
def rows(c,q,args=()): return [dict(r) for r in c.execute(q,args)]
def alert(c,uid,kind,msg,t): c.execute('INSERT INTO alerts(user_id,kind,message,created) VALUES(?,?,?,?)',(uid,kind,msg,t))
def init():
 with db() as c:
  c.executescript('''PRAGMA journal_mode=WAL;
  CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,username TEXT UNIQUE,name TEXT,password TEXT,role TEXT,active INTEGER DEFAULT 1);
  CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER REFERENCES users(id),expires INTEGER);
  CREATE TABLE IF NOT EXISTS duty(user_id INTEGER PRIMARY KEY REFERENCES users(id),started INTEGER,until INTEGER,status TEXT,last_seen INTEGER,lat REAL,lon REAL,accuracy REAL,anchor_lat REAL,anchor_lon REAL,anchor_at INTEGER,stop_id INTEGER,zone_id INTEGER);
  CREATE TABLE IF NOT EXISTS zones(id INTEGER PRIMARY KEY,name TEXT,lat REAL,lon REAL,radius REAL);
  CREATE TABLE IF NOT EXISTS points(id INTEGER PRIMARY KEY,user_id INTEGER,lat REAL,lon REAL,accuracy REAL,created INTEGER);
  CREATE TABLE IF NOT EXISTS visits(id INTEGER PRIMARY KEY,user_id INTEGER,lat REAL,lon REAL,arrival INTEGER,departure INTEGER,complaint TEXT DEFAULT '');
  CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY,user_id INTEGER,kind TEXT,message TEXT,created INTEGER,ack INTEGER DEFAULT 0);
  CREATE TABLE IF NOT EXISTS invoices(id INTEGER PRIMARY KEY,user_id INTEGER,request_id TEXT,complaint TEXT,customer TEXT,items TEXT,visit INTEGER,home INTEGER,other INTEGER,discount INTEGER,total INTEGER,payment TEXT,created INTEGER,day TEXT,UNIQUE(user_id,request_id));
  CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY,user_id INTEGER,request_id TEXT,name TEXT,amount INTEGER,notes TEXT,status TEXT DEFAULT 'Pending',created INTEGER,day TEXT,UNIQUE(user_id,request_id));
  CREATE TABLE IF NOT EXISTS settlements(id INTEGER PRIMARY KEY,user_id INTEGER,amount INTEGER,notes TEXT,created INTEGER,day TEXT);
  CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,complaint TEXT UNIQUE,customer TEXT,area TEXT,description TEXT,user_id INTEGER,status TEXT DEFAULT 'Assigned');
  ''')
  if not c.execute('SELECT 1 FROM users').fetchone():
   demo=os.environ.get('FIELDPRO_DEMO','1')=='1'; admin=os.environ.get('FIELDPRO_ADMIN_PASSWORD','Admin123!' if demo else '')
   if not admin: raise RuntimeError('Set FIELDPRO_ADMIN_PASSWORD')
   c.execute('INSERT INTO users(username,name,password,role) VALUES(?,?,?,?)',('admin','ESC Administrator',pw(admin),'admin'))
   if demo:
    for i in range(1,4): c.execute('INSERT INTO users(username,name,password,role) VALUES(?,?,?,?)',(f'tech{i}',f'Technician {i:02}',pw('Tech123!'),'tech'))
    c.execute('INSERT INTO jobs(complaint,customer,area,description,user_id) VALUES(?,?,?,?,?)',('DEMO-1001','Sample customer','Township','Refrigerator inspection',2))

def close_visit(c,d,t):
 if d and d['stop_id']: c.execute('UPDATE visits SET departure=? WHERE id=? AND departure IS NULL',(t,d['stop_id']))
def reset_stop(c,uid,d,t):
 close_visit(c,d,t); c.execute('UPDATE duty SET anchor_lat=NULL,anchor_lon=NULL,anchor_at=NULL,stop_id=NULL WHERE user_id=?',(uid,))
def maintain(c,t):
 for d in c.execute("SELECT * FROM duty WHERE status!='off' AND (until<=? OR last_seen<?)",(t,t-OFFLINE)).fetchall():
  uid=d['user_id']
  if d['until']<=t:
   reset_stop(c,uid,d,d['until']); c.execute("UPDATE duty SET status='off',lat=NULL,lon=NULL,accuracy=NULL,zone_id=NULL WHERE user_id=?",(uid,))
  elif d['status']!='offline':
   reset_stop(c,uid,d,d['last_seen']); c.execute("UPDATE duty SET status='offline' WHERE user_id=?",(uid,)); alert(c,uid,'offline','No tracking heartbeat for 90 seconds.',t)
 c.execute('DELETE FROM points WHERE created<?',(t-30*86400,)); c.execute('DELETE FROM visits WHERE arrival<?',(t-30*86400,)); c.execute('DELETE FROM alerts WHERE created<?',(t-90*86400,)); c.execute('DELETE FROM sessions WHERE expires<?',(t,))
def track(c,uid,b,t):
 d=c.execute('SELECT * FROM duty WHERE user_id=?',(uid,)).fetchone()
 if not d or d['status']=='off' or d['until']<=t: raise ValueError('Start duty first')
 kind=b.get('status','moving'); zone=None; lat=lon=acc=None
 if kind=='safe':
  zone=c.execute('SELECT * FROM zones WHERE id=?',(b.get('zone_id'),)).fetchone(); kind='safe' if zone else 'uncertain'
 elif kind in ('moving','location'):
  lat=float(b['lat']); lon=float(b['lon']); acc=float(b['accuracy']);
  if not all(map(math.isfinite,(lat,lon,acc))) or not -90<=lat<=90 or not -180<=lon<=180 or not 0<=acc<=10000: raise ValueError('Invalid location')
  for z in c.execute('SELECT * FROM zones'):
   if dist(lat,lon,z['lat'],z['lon'])<=z['radius']+acc: zone=z; break
  kind='safe' if zone else ('approximate' if 10<acc<=50 else ('uncertain' if acc>50 else 'moving'))
 elif kind not in ('gps_disabled','permission_denied','uncertain','waiting'): raise ValueError('Invalid tracking status')
 if kind in ('gps_disabled','permission_denied') and d['status']!=kind: alert(c,uid,kind,'Location disabled or permission removed; check technician device.',t)
 if kind!='moving':
  reset_stop(c,uid,d,t)
  if kind in ('safe','uncertain'): c.execute('UPDATE duty SET lat=NULL,lon=NULL,accuracy=NULL WHERE user_id=?',(uid,))
  elif kind=='approximate': c.execute('UPDATE duty SET lat=?,lon=?,accuracy=? WHERE user_id=?',(lat,lon,acc,uid))
  c.execute('UPDATE duty SET status=?,last_seen=?,zone_id=? WHERE user_id=?',(kind,t,zone['id'] if zone else None,uid)); return {'status':kind}
 if d['anchor_at'] is None or t-d['last_seen']>OFFLINE or dist(lat,lon,d['anchor_lat'],d['anchor_lon'])>10:
  reset_stop(c,uid,d,t); c.execute('UPDATE duty SET anchor_lat=?,anchor_lon=?,anchor_at=? WHERE user_id=?',(lat,lon,t,uid)); stop_id=None
 else:
  stop_id=d['stop_id']
  if not stop_id and t-d['anchor_at']>=STOP:
   stop_id=c.execute('INSERT INTO visits(user_id,lat,lon,arrival) VALUES(?,?,?,?)',(uid,d['anchor_lat'],d['anchor_lon'],d['anchor_at'])).lastrowid
   c.execute('UPDATE duty SET stop_id=? WHERE user_id=?',(stop_id,uid)); alert(c,uid,'stop','30-minute stop detected; link to complaint or review.',t)
 kind='stopped' if stop_id else 'moving'
 c.execute('UPDATE duty SET status=?,last_seen=?,lat=?,lon=?,accuracy=?,zone_id=NULL WHERE user_id=?',(kind,t,lat,lon,acc,uid)); c.execute('INSERT INTO points(user_id,lat,lon,accuracy,created) VALUES(?,?,?,?,?)',(uid,lat,lon,acc,t)); return {'status':kind}

def summary(c,start,end,uid=None):
 out=[]
 for u in c.execute("SELECT id,name,username FROM users WHERE role='tech'"+(" AND id=?" if uid else ''),((uid,) if uid else ())):
  args=(u['id'],start,end); a=c.execute("SELECT COALESCE(SUM(total),0) sales,COALESCE(SUM(CASE WHEN payment='Cash' THEN total ELSE 0 END),0) cash,COUNT(*) jobs FROM invoices WHERE user_id=? AND day BETWEEN ? AND ?",args).fetchone(); e=c.execute("SELECT COALESCE(SUM(amount),0) expenses,COALESCE(SUM(CASE WHEN status='Approved' THEN amount ELSE 0 END),0) approved FROM expenses WHERE user_id=? AND day BETWEEN ? AND ?",args).fetchone(); s=c.execute('SELECT COALESCE(SUM(amount),0) submitted FROM settlements WHERE user_id=? AND day BETWEEN ? AND ?',args).fetchone(); life=c.execute("SELECT COALESCE((SELECT SUM(total) FROM invoices WHERE user_id=? AND payment='Cash' AND day<=?),0)-COALESCE((SELECT SUM(amount) FROM expenses WHERE user_id=? AND status='Approved' AND day<=?),0)-COALESCE((SELECT SUM(amount) FROM settlements WHERE user_id=? AND day<=?),0)",(u['id'],end,u['id'],end,u['id'],end)).fetchone()[0]
  out.append({**dict(u),**dict(a),**dict(e),**dict(s),'balance':a['cash']-e['approved']-s['submitted'],'outstanding':life})
 return out

def dispatch(c,u,path,b,t):
 uid=u['id']; admin=u['role']=='admin'
 if path=='/api/me': return {k:u[k] for k in ('id','name','role','username')}
 if path=='/api/logout': return {'ok':True}
 if path=='/api/data':
  start=clean(b.get('start') or day(t)); end=clean(b.get('end') or day(t)); datetime.fromisoformat(start);datetime.fromisoformat(end)
  if start>end: raise ValueError('Invalid date range')
  where='' if admin else ' AND user_id=?'; args=(start,end)+(() if admin else (uid,));
  return {'me':{k:u[k] for k in ('id','name','role')},'summary':summary(c,start,end,None if admin else uid),'invoices':rows(c,'SELECT * FROM invoices WHERE day BETWEEN ? AND ?'+where+' ORDER BY id DESC',args),'expenses':rows(c,'SELECT * FROM expenses WHERE day BETWEEN ? AND ?'+where+' ORDER BY id DESC',args),'settlements':rows(c,'SELECT * FROM settlements WHERE day BETWEEN ? AND ?'+where+' ORDER BY id DESC',args),'jobs':rows(c,'SELECT * FROM jobs WHERE 1=1'+where+' ORDER BY id DESC',() if admin else (uid,)),'duty':rows(c,'SELECT duty.user_id,duty.status,duty.started,duty.until,duty.last_seen,duty.lat,duty.lon,duty.accuracy,duty.zone_id,users.name FROM duty JOIN users ON users.id=duty.user_id'+('' if admin else ' WHERE duty.user_id=?'),() if admin else (uid,)),'zones':rows(c,'SELECT * FROM zones') if admin else [],'visits':rows(c,'SELECT * FROM visits WHERE arrival>=?'+where+' ORDER BY id DESC LIMIT 500',(t-30*86400,)+(() if admin else (uid,))),'alerts':rows(c,'SELECT alerts.*,users.name FROM alerts JOIN users ON users.id=alerts.user_id ORDER BY id DESC LIMIT 100') if admin else [],'users':rows(c,"SELECT id,name,username,active FROM users WHERE role='tech'") if admin else []}
 if path=='/api/zones': return rows(c,'SELECT * FROM zones')
 if path=='/api/password':
  old=str(b.get('old','')); new=str(b.get('new',''))
  if not verify(old,u['password']) or len(new)<10: raise ValueError('Current password incorrect or new password under 10 characters')
  c.execute('UPDATE users SET password=? WHERE id=?',(pw(new),uid)); return {'ok':True}
 if path=='/api/duty/start' and not admin:
  d=c.execute('SELECT * FROM duty WHERE user_id=?',(uid,)).fetchone()
  if d and d['status']!='off' and d['until']>t: return {'until':d['until']}
  c.execute("INSERT OR REPLACE INTO duty(user_id,started,until,status,last_seen) VALUES(?,?,?,'waiting',?)",(uid,t,t+SHIFT,t)); return {'until':t+SHIFT}
 if path=='/api/duty/end' and not admin:
  d=c.execute('SELECT * FROM duty WHERE user_id=?',(uid,)).fetchone(); reset_stop(c,uid,d,t); c.execute("UPDATE duty SET status='off',lat=NULL,lon=NULL,accuracy=NULL,zone_id=NULL,last_seen=? WHERE user_id=?",(t,uid)); return {'ok':True}
 if path=='/api/track' and not admin: return track(c,uid,b,t)
 if path=='/api/invoice' and not admin:
  rid=clean(b.get('request_id')); complaint=clean(b.get('complaint')); customer=clean(b.get('customer')); payment=b.get('payment'); items=[]
  if not rid or not complaint or payment not in ('Cash','Bank transfer','Unpaid'): raise ValueError('Complaint, request ID and payment required')
  old=c.execute('SELECT * FROM invoices WHERE user_id=? AND request_id=?',(uid,rid)).fetchone()
  if old:return dict(old)
  for it in b.get('items',[]):
   name=clean(it.get('name')); qty=int(it.get('qty',1)); price=money(it.get('price',0));
   if not name or not 1<=qty<=1000: raise ValueError('Invalid part')
   items.append({'name':name,'qty':qty,'price':price})
  visit,home,other,discount=[money(b.get(k,0)) for k in ('visit','home','other','discount')]; total=sum(i['qty']*i['price'] for i in items)+visit+home+other-discount
  if total<0: raise ValueError('Discount exceeds charges')
  i=c.execute('INSERT INTO invoices(user_id,request_id,complaint,customer,items,visit,home,other,discount,total,payment,created,day) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(uid,rid,complaint,customer,json.dumps(items),visit,home,other,discount,total,payment,t,day(t))).lastrowid
  return dict(c.execute('SELECT * FROM invoices WHERE id=?',(i,)).fetchone())
 if path=='/api/expense' and not admin:
  name=clean(b.get('name')); rid=clean(b.get('request_id')); amount=money(b.get('amount',0))
  if not name or not rid or amount<=0: raise ValueError('Expense name and positive amount required')
  c.execute('INSERT OR IGNORE INTO expenses(user_id,request_id,name,amount,notes,created,day) VALUES(?,?,?,?,?,?,?)',(uid,rid,name,amount,clean(b.get('notes'),300),t,day(t))); return {'ok':True}
 if path=='/api/job/status' and not admin:
  if b.get('status') not in ('Assigned','In progress','Completed'): raise ValueError('Invalid status')
  c.execute('UPDATE jobs SET status=? WHERE id=? AND user_id=?',(b['status'],b['id'],uid)); return {'ok':True}
 if path=='/api/visit/link':
  c.execute('UPDATE visits SET complaint=? WHERE id=?'+('' if admin else ' AND user_id=?'),(clean(b.get('complaint')),b['id'])+(() if admin else (uid,))); return {'ok':True}
 if not admin: raise PermissionError('Admin access required')
 if path=='/api/zone/add':
  lat=float(b['lat']);lon=float(b['lon']);r=float(b.get('radius',10)); name=clean(b.get('name'))
  if not name or not -90<=lat<=90 or not -180<=lon<=180 or not 10<=r<=1000: raise ValueError('Invalid safe zone')
  c.execute('INSERT INTO zones(name,lat,lon,radius) VALUES(?,?,?,?)',(name,lat,lon,r));return {'ok':True}
 if path=='/api/zone/delete': c.execute('DELETE FROM zones WHERE id=?',(b['id'],));return {'ok':True}
 if path=='/api/expense/review':
  if b.get('status') not in ('Approved','Rejected'):raise ValueError('Invalid decision')
  c.execute("UPDATE expenses SET status=? WHERE id=? AND status='Pending'",(b['status'],b['id']));return {'ok':True}
 if path=='/api/settlement':
  amount=money(b.get('amount',0)); tech=int(b['user_id'])
  if not amount or not c.execute("SELECT 1 FROM users WHERE id=? AND role='tech'",(tech,)).fetchone():raise ValueError('Invalid settlement')
  c.execute('INSERT INTO settlements(user_id,amount,notes,created,day) VALUES(?,?,?,?,?)',(tech,amount,clean(b.get('notes')),t,day(t)));return {'ok':True}
 if path=='/api/user/add':
  username=clean(b.get('username')); name=clean(b.get('name')); password=str(b.get('password',''))
  if not re.fullmatch(r'[a-zA-Z0-9_.-]{3,40}',username) or not name or len(password)<10:raise ValueError('Username 3–40 characters and password at least 10 required')
  c.execute("INSERT INTO users(username,name,password,role) VALUES(?,?,?,'tech')",(username,name,pw(password)));return {'ok':True}
 if path=='/api/job/add':
  tech=int(b['user_id']); complaint=clean(b.get('complaint'))
  if not complaint or not c.execute("SELECT 1 FROM users WHERE id=? AND role='tech'",(tech,)).fetchone():raise ValueError('Complaint and technician required')
  c.execute('INSERT INTO jobs(complaint,customer,area,description,user_id) VALUES(?,?,?,?,?)',(complaint,clean(b.get('customer')),clean(b.get('area')),clean(b.get('description'),300),tech));return {'ok':True}
 if path=='/api/alert/ack': c.execute('UPDATE alerts SET ack=1 WHERE id=?',(b['id'],));return {'ok':True}
 if path=='/api/route': return rows(c,'SELECT lat,lon,accuracy,created FROM points WHERE user_id=? AND created>=? ORDER BY created LIMIT 10000',(int(b['user_id']),t-86400))
 raise ValueError('Unknown action')

class Handler(BaseHTTPRequestHandler):
 def reply(self,data,code=200):
  raw=json.dumps(data).encode();self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',len(raw));self.end_headers();self.wfile.write(raw)
 def do_GET(self):
  path=urlparse(self.path).path; name={'/':'index.html','/app':'index.html','/index.html':'index.html','/style.css':'style.css','/app.js':'app.js'}.get(path)
  if not name:self.send_error(404);return
  raw=(ROOT/'web'/name).read_bytes();self.send_response(200);self.send_header('Content-Type',{'html':'text/html; charset=utf-8','css':'text/css','js':'text/javascript'}[name.split('.')[-1]]);self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(raw)
 def do_POST(self):
  try:
   n=int(self.headers.get('Content-Length','0')); 
   if n>1000000:raise ValueError('Request too large')
   b=json.loads(self.rfile.read(n) or b'{}'); path=urlparse(self.path).path;t=now()
   with db() as c:
    if path=='/api/login':
     u=c.execute('SELECT * FROM users WHERE username=? AND active=1',(clean(b.get('username')),)).fetchone()
     if not u or not verify(str(b.get('password','')),u['password']): self.reply({'error':'Invalid credentials'},401);return
     token=secrets.token_urlsafe(32);c.execute('INSERT INTO sessions VALUES(?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),u['id'],t+7*86400)); result={'token':token,'name':u['name'],'role':u['role']}
    else:
     token=self.headers.get('Authorization','').removeprefix('Bearer '); key=hashlib.sha256(token.encode()).hexdigest();u=c.execute('SELECT users.* FROM sessions JOIN users ON users.id=sessions.user_id WHERE token=? AND expires>? AND active=1',(key,t)).fetchone()
     if not u:self.reply({'error':'Please sign in'},401);return
     maintain(c,t);result=dispatch(c,u,path,b,t)
     if path=='/api/logout':
      if u['role']=='tech': dispatch(c,u,'/api/duty/end',{},t)
      c.execute('DELETE FROM sessions WHERE token=?',(key,))
   self.reply(result)
  except PermissionError as e:self.reply({'error':str(e)},403)
  except (ValueError,KeyError,TypeError,sqlite3.IntegrityError,OverflowError) as e:self.reply({'error':str(e)},400)
  except Exception as e:print(repr(e));self.reply({'error':'Server error'},500)

def watcher():
 while True:
  try:
   with db() as c:maintain(c,now())
  except Exception as e:print('watcher',e)
  time.sleep(5)
if __name__=='__main__':
 init();threading.Thread(target=watcher,daemon=True).start();host=os.environ.get('FIELDPRO_HOST','127.0.0.1');port=int(os.environ.get('PORT','8080'));print(f'Field Pro running at http://{host}:{port}',flush=True);ThreadingHTTPServer((host,port),Handler).serve_forever()
