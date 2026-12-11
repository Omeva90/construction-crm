"""Buildline CRM — standard-library HTTP/SQLite application."""
import os, json, sqlite3, secrets, hashlib, hmac, csv, io, re, time
from pathlib import Path
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from contextlib import contextmanager
from http.cookies import SimpleCookie

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get('CRM_DB', str(ROOT / 'data' / 'crm.sqlite3')))
SECURE = os.environ.get('CRM_SECURE_COOKIE') == '1'
STATUSES = ['New','Scheduled','Presented','Follow-up','Sold','Lost','No show','Cancelled']
PROJECT_STAGES = ['Pending financing','Ready to schedule','Scheduled','In progress','Completed','Cancelled']
ROLES = ['admin','manager','sales']
PRODUCTS = ['Roofing','Bathroom','Kitchen','Windows','HVAC','Landscaping','Solar','Other']

def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def today(): return date.today().isoformat()
def password(p):
    s=secrets.token_hex(16); return s+'$'+hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(s),310000).hex()
def verify(p, stored):
    s, v=stored.split('$'); return hmac.compare_digest(v,hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(s),310000).hex())
@contextmanager
def db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c=sqlite3.connect(DB, timeout=15); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA busy_timeout=15000')
    try:
        yield c; c.commit()
    except Exception: c.rollback(); raise
    finally: c.close()
def initialize():
    with db() as c:
        c.executescript('''PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE COLLATE NOCASE NOT NULL, password TEXT NOT NULL, role TEXT NOT NULL, branch TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, target_cents INTEGER NOT NULL DEFAULT 0, commission_bps INTEGER NOT NULL DEFAULT 1000);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), csrf TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS leads(id INTEGER PRIMARY KEY, external_id TEXT UNIQUE, customer TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '', product TEXT NOT NULL, source TEXT NOT NULL DEFAULT '', owner_id INTEGER REFERENCES users(id), branch TEXT NOT NULL, status TEXT NOT NULL, received_date TEXT NOT NULL, appointment TEXT NOT NULL DEFAULT '', followup TEXT NOT NULL DEFAULT '', estimate_cents INTEGER NOT NULL DEFAULT 0, notes TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY, lead_id INTEGER UNIQUE NOT NULL REFERENCES leads(id), contract_cents INTEGER NOT NULL, signed_date TEXT NOT NULL, stage TEXT NOT NULL, collected_cents INTEGER NOT NULL DEFAULT 0, cost_cents INTEGER NOT NULL DEFAULT 0, finance TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, actor_id INTEGER NOT NULL REFERENCES users(id), action TEXT NOT NULL, entity TEXT NOT NULL, entity_id INTEGER, detail TEXT NOT NULL, at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS leads_owner ON leads(owner_id); CREATE INDEX IF NOT EXISTS leads_date ON leads(received_date); CREATE INDEX IF NOT EXISTS projects_date ON projects(signed_date);''')
        if not c.execute('SELECT 1 FROM users').fetchone():
            p=os.environ.get('CRM_ADMIN_PASSWORD'); demo=os.environ.get('CRM_DEMO')=='1'
            if not p and not demo: raise SystemExit('Set CRM_ADMIN_PASSWORD (at least 12 characters) before first launch, or CRM_DEMO=1 for local sample data.')
            if p and len(p)<12: raise SystemExit('CRM_ADMIN_PASSWORD must contain at least 12 characters.')
            c.execute('INSERT INTO users(name,email,password,role,branch) VALUES(?,?,?,?,?)',('Company Owner',os.environ.get('CRM_ADMIN_EMAIL','owner@buildline.local'),password(p or 'DemoBuildline2026!'),'admin','HQ'))
            if demo: seed(c)

def seed(c):
    import random
    from datetime import timedelta
    r=random.Random(15)
    names=[('Alex Morgan','Sacramento'),('Jordan Lee','Los Angeles'),('Taylor Brooks','Bay Area'),('Casey Rivera','Sacramento'),('Sam Wilson','San Diego'),('Drew Parker','Los Angeles')]
    for i,(name,branch) in enumerate(names):
        uid=c.execute('INSERT INTO users(name,email,password,role,branch,target_cents) VALUES(?,?,?,?,?,?)',(name,f'rep{i+1}@buildline.local',password('DemoBuildline2026!'),'sales',branch,35000000)).lastrowid
        for j in range(19-i):
            status='Sold' if j<7-i//2 else r.choice(['New','Scheduled','Presented','Follow-up','Lost','No show'])
            d=(date.today()-timedelta(days=r.randint(0, min(8,date.today().day-1)))).isoformat(); amount=r.randrange(15,80)*100000
            lid=c.execute('INSERT INTO leads(customer,product,source,owner_id,branch,status,received_date,appointment,followup,estimate_cents,notes,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(f'Sample homeowner {i+1}-{j+1}',r.choice(PRODUCTS[:-1]),r.choice(['Referral','Telemarketing','Website']),uid,branch,status,d,d+'T10:00' if status=='Scheduled' else '',today() if status=='Follow-up' else '',amount,'Fictional demonstration record',now())).lastrowid
            if status=='Sold': c.execute('INSERT INTO projects(lead_id,contract_cents,signed_date,stage,collected_cents,cost_cents,finance,updated) VALUES(?,?,?,?,?,?,?,?)',(lid,amount,d,r.choice(PROJECT_STAGES[:-1]),amount//3,amount//2,'Cash',now()))

def asdict(row): return dict(row) if row else None
def rows(c,sql,params=()): return [dict(x) for x in c.execute(sql,params)]
def clean(v,n=250): return str(v or '').strip()[:n]
def req(v,label,n=250):
    s=clean(v,n)
    if not s: raise ValueError(label+' is required.')
    return s
def enum(v,choices,label):
    if v not in choices: raise ValueError('Invalid '+label+'.')
    return v
def money(v):
    from decimal import Decimal, InvalidOperation
    try:
        d=Decimal(str(v or '0')); assert d.is_finite() and 0<=d<=100000000 and d.as_tuple().exponent>=-2
        return int(d*100)
    except (InvalidOperation,AssertionError,ValueError,OverflowError): raise ValueError('Enter a nonnegative dollar amount with at most two decimals.')
def day(v,label,optional=False):
    if optional and not v: return ''
    try: return date.fromisoformat(str(v)).isoformat()
    except (ValueError,TypeError): raise ValueError('Invalid '+label+'.')
def appt(v):
    if not v: return ''
    try: return datetime.fromisoformat(str(v)).isoformat(timespec='minutes')
    except ValueError: raise ValueError('Invalid appointment date/time.')
def audit(c,u,action,entity,id,detail): c.execute('INSERT INTO audit(actor_id,action,entity,entity_id,detail,at) VALUES(?,?,?,?,?,?)',(u['id'],action,entity,id,detail,now()))
def allowed(u,lead): return u['role']=='admin' or (u['role']=='manager' and lead['branch']==u['branch']) or lead['owner_id']==u['id']
def getlead(c,u,id):
    l=c.execute('SELECT * FROM leads WHERE id=?',(id,)).fetchone()
    if not l or not allowed(u,l): raise PermissionError('Lead not available.')
    return l
def savelead(c,u,d,id=None):
    old=getlead(c,u,id) if id else None
    owner=d.get('owner_id'); owner=int(owner) if owner not in ('',None) else None
    if u['role']=='sales': owner=u['id']
    branch=req(d.get('branch') or u['branch'],'Branch',80)
    if owner:
        rep=c.execute('SELECT * FROM users WHERE id=?',(owner,)).fetchone()
        if not rep or (not rep['active'] and (not old or old['owner_id']!=owner)): raise ValueError('Choose an active team member.')
        branch=rep['branch']
    if u['role']=='manager' and branch!=u['branch']: raise PermissionError('Cannot assign outside your branch.')
    status=enum(d.get('status','New'),STATUSES,'lead status')
    existing=c.execute('SELECT * FROM projects WHERE lead_id=?',(id,)).fetchone() if id else None
    if existing and status not in ('Sold','Cancelled'): raise ValueError('A signed lead must remain Sold or Cancelled; manage its project stage.')
    if status=='Cancelled' and existing and existing['stage']!='Cancelled': raise ValueError('Cancel the linked project first.')
    if status=='Sold' and existing and existing['stage']=='Cancelled': raise ValueError('Reactivate the linked project first.')
    amount=money(d.get('estimate')); contract=money(d.get('contract')) if status=='Sold' and not existing else None
    if status=='Sold' and not existing and not contract: raise ValueError('Enter the signed contract amount.')
    values=(clean(d.get('external_id')) or None,req(d.get('customer'),'Customer'),clean(d.get('phone'),80),clean(d.get('email')),clean(d.get('address'),500),req(d.get('product'),'Product',100),clean(d.get('source'),100),owner,branch,status,day(d.get('received_date') or today(),'received date'),appt(d.get('appointment')),day(d.get('followup'),'follow-up date',True),amount,clean(d.get('notes'),10000),now())
    if id: c.execute('UPDATE leads SET external_id=?,customer=?,phone=?,email=?,address=?,product=?,source=?,owner_id=?,branch=?,status=?,received_date=?,appointment=?,followup=?,estimate_cents=?,notes=?,updated=? WHERE id=?',values+(id,))
    else: id=c.execute('INSERT INTO leads(external_id,customer,phone,email,address,product,source,owner_id,branch,status,received_date,appointment,followup,estimate_cents,notes,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',values).lastrowid
    if contract:
        pid=c.execute('INSERT INTO projects(lead_id,contract_cents,signed_date,stage,updated) VALUES(?,?,?,?,?)',(id,contract,day(d.get('signed_date') or today(),'signed date'),'Pending financing',now())).lastrowid
        audit(c,u,'create','project',pid,'Created from signed lead')
    audit(c,u,'update' if old else 'create','lead',id,f'{status}; owner {owner or "unassigned"}')
    return id

def saveproject(c,u,d,id):
    p=c.execute('SELECT * FROM projects WHERE id=?',(id,)).fetchone()
    if not p: raise ValueError('Project not found.')
    l=getlead(c,u,p['lead_id'])
    if u['role']=='sales':
        c.execute('UPDATE projects SET notes=?,updated=? WHERE id=?',(clean(d.get('notes'),10000),now(),id)); audit(c,u,'update','project',id,'Sales notes updated'); return
    stage=enum(d.get('stage'),PROJECT_STAGES,'project stage'); contract=money(d.get('contract')); collected=money(d.get('collected')); cost=money(d.get('cost'))
    if not contract or collected>contract: raise ValueError('Contract must be positive; collected cannot exceed contract.')
    c.execute('UPDATE projects SET contract_cents=?,signed_date=?,stage=?,collected_cents=?,cost_cents=?,finance=?,notes=?,updated=? WHERE id=?',(contract,day(d.get('signed_date'),'signed date'),stage,collected,cost,clean(d.get('finance'),100),clean(d.get('notes'),10000),now(),id))
    c.execute('UPDATE leads SET status=?,updated=? WHERE id=?',('Cancelled' if stage=='Cancelled' else 'Sold',now(),l['id']))
    audit(c,u,'update','project',id,f'{stage}; contract {contract}; collected {collected}; cost {cost}')

def saveuser(c,u,d,id=None):
    editing=id is not None
    if u['role']!='admin': raise PermissionError('Owner access required.')
    role=enum(d.get('role'),ROLES,'role'); active=1 if d.get('active',True) else 0
    if id==u['id'] and (role!='admin' or not active): raise ValueError('You cannot disable or demote your own owner account.')
    email=req(d.get('email'),'Email');
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email): raise ValueError('Enter a valid email.')
    p=clean(d.get('password'),200)
    if (not id or p) and len(p)<12: raise ValueError('Password must have at least 12 characters.')
    commission=money(d.get('commission',10));
    if commission>10000: raise ValueError('Commission must be 0–100%.')
    vals=(req(d.get('name'),'Name'),email,role,req(d.get('branch'),'Branch',80),active,money(d.get('target')),commission)
    if id:
        if not c.execute('SELECT 1 FROM users WHERE id=?',(id,)).fetchone(): raise ValueError('Team member not found.')
        c.execute('UPDATE users SET name=?,email=?,role=?,branch=?,active=?,target_cents=?,commission_bps=? WHERE id=?',vals+(id,))
        if p: c.execute('UPDATE users SET password=? WHERE id=?',(password(p),id))
        if p or not active: c.execute('DELETE FROM sessions WHERE user_id=?',(id,))
    else: id=c.execute('INSERT INTO users(name,email,role,branch,active,target_cents,commission_bps,password) VALUES(?,?,?,?,?,?,?,?)',vals+(password(p),)).lastrowid
    audit(c,u,'update' if editing else 'create','user',id,'Team profile saved'); return id

PUBLIC_USER='id,name,role,branch,active,target_cents,commission_bps'
def snapshot(c,u):
    # Leaderboard is aggregate only; customer data is role-scoped.
    users=rows(c,'SELECT '+PUBLIC_USER+' FROM users ORDER BY name')
    if u['role']!='admin':
        for member in users:
            if member['id']!=u['id']: member.pop('commission_bps',None)
    allleads=rows(c,'SELECT id,owner_id,branch,status,received_date FROM leads')
    allprojects=rows(c,'SELECT p.id,p.lead_id,p.contract_cents,p.signed_date,p.stage,l.owner_id,l.branch FROM projects p JOIN leads l ON l.id=p.lead_id')
    if u['role']=='sales': where=' WHERE l.owner_id=?'; params=(u['id'],)
    elif u['role']=='manager': where=' WHERE l.branch=?'; params=(u['branch'],)
    else: where=''; params=()
    leads=rows(c,'SELECT l.* FROM leads l'+where+' ORDER BY l.updated DESC',params)
    projects=rows(c,'SELECT p.*,l.customer,l.product,l.owner_id,l.branch FROM projects p JOIN leads l ON l.id=p.lead_id'+where+' ORDER BY p.updated DESC',params)
    if u['role']=='sales':
        for p in projects: p.pop('cost_cents',None)
    team=rows(c,'SELECT '+PUBLIC_USER+',email FROM users ORDER BY name') if u['role']=='admin' else []
    log=rows(c,'SELECT a.*,u.name actor FROM audit a JOIN users u ON a.actor_id=u.id ORDER BY a.id DESC LIMIT 200') if u['role']=='admin' else []
    return dict(me={k:u[k] for k in PUBLIC_USER.split(',')},users=users,leads=leads,projects=projects,metrics_leads=allleads,metrics_projects=allprojects,team=team,audit=log,statuses=STATUSES,stages=PROJECT_STAGES,products=PRODUCTS)

class Handler(BaseHTTPRequestHandler):
    def respond(self,status,data,typ='application/json',headers=None):
        b=json.dumps(data,ensure_ascii=False).encode() if typ=='application/json' else data
        self.send_response(status); self.send_header('Content-Type',typ); self.send_header('Content-Length',str(len(b))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('X-Frame-Options','DENY'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(b)
    def cookie(self,token,age=43200): return f'crm_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}'+('; Secure' if SECURE else '')
    def session(self,c):
        cookie=SimpleCookie(self.headers.get('Cookie','')); token=cookie['crm_session'].value if 'crm_session' in cookie else ''
        return c.execute('SELECT u.*,s.csrf,s.token FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>? AND u.active=1',(token,int(time.time()))).fetchone()
    def do_GET(self): self.handle_request('GET')
    def do_POST(self): self.handle_request('POST')
    def do_PUT(self): self.handle_request('PUT')
    def handle_request(self,method):
        path=urlparse(self.path).path
        try:
            if method=='GET' and path in ('/','/app.js','/style.css','/manifest.webmanifest','/icon.svg'):
                file={'/':'index.html','/app.js':'app.js','/style.css':'style.css','/manifest.webmanifest':'manifest.webmanifest','/icon.svg':'icon.svg'}[path]; typ={'/':'text/html; charset=utf-8','/app.js':'application/javascript; charset=utf-8','/style.css':'text/css; charset=utf-8','/manifest.webmanifest':'application/manifest+json','/icon.svg':'image/svg+xml'}[path]; return self.respond(200,(ROOT/'static'/file).read_bytes(),typ)
            if method!='GET':
                n=int(self.headers.get('Content-Length','0'))
                if n>5_000_000: return self.respond(413,{'error':'Upload exceeds 5 MB.'})
                d=json.loads(self.rfile.read(n) or b'{}')
                if not isinstance(d,dict): raise ValueError('Expected an object.')
            with db() as c:
                if path=='/api/login' and method=='POST':
                    if self.headers.get('Content-Type','').split(';')[0]!='application/json': raise ValueError('JSON required.')
                    u=c.execute('SELECT * FROM users WHERE email=? AND active=1',(clean(d.get('email')),)).fetchone()
                    if not u or not verify(str(d.get('password','')),u['password']): return self.respond(401,{'error':'Invalid email or password.'})
                    token=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(32); c.execute('DELETE FROM sessions WHERE expires<?',(int(time.time()),)); c.execute('INSERT INTO sessions VALUES(?,?,?,?)',(token,u['id'],csrf,int(time.time())+43200)); c.commit(); return self.respond(200,{'csrf':csrf},headers={'Set-Cookie':self.cookie(token)})
                u=self.session(c)
                if not u: return self.respond(401,{'error':'Sign in required.'})
                if method!='GET' and not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),u['csrf']): return self.respond(403,{'error':'Session validation failed.'})
                if path=='/api/state' and method=='GET': return self.respond(200,dict(snapshot(c,u),csrf=u['csrf']))
                if path=='/api/logout' and method=='POST': c.execute('DELETE FROM sessions WHERE token=?',(u['token'],)); c.commit(); return self.respond(200,{},headers={'Set-Cookie':self.cookie('',0)})
                if path=='/api/leads' and method=='POST': result={'id':savelead(c,u,d)}
                elif re.fullmatch('/api/leads/\\d+',path) and method=='PUT': result={'id':savelead(c,u,d,int(path.split('/')[-1]))}
                elif re.fullmatch('/api/projects/\\d+',path) and method=='PUT': saveproject(c,u,d,int(path.split('/')[-1])); result={}
                elif path=='/api/users' and method=='POST': result={'id':saveuser(c,u,d)}
                elif re.fullmatch('/api/users/\\d+',path) and method=='PUT': result={'id':saveuser(c,u,d,int(path.split('/')[-1]))}
                elif path=='/api/import' and method=='POST':
                    if u['role']=='sales': raise PermissionError('Manager or owner access required.')
                    reader=csv.DictReader(io.StringIO(str(d.get('csv','')).lstrip('\ufeff')))
                    if not reader.fieldnames or not {'customer','product'}.issubset(reader.fieldnames): raise ValueError('CSV must contain customer and product headers.')
                    count=0
                    for line,item in enumerate(reader,2):
                        if line>2001: raise ValueError('Maximum 2,000 rows per import.')
                        try:
                            if item.get('owner_email'):
                                rep=c.execute('SELECT id FROM users WHERE email=?',(item['owner_email'].strip(),)).fetchone()
                                if not rep: raise ValueError('Unknown owner email.')
                                item['owner_id']=rep['id']
                            ext=clean(item.get('external_id')); old=c.execute('SELECT id FROM leads WHERE external_id=?',(ext,)).fetchone() if ext else None
                            savelead(c,u,item,old['id'] if old else None); count+=1
                        except (ValueError,PermissionError,sqlite3.IntegrityError) as e: raise ValueError(f'CSV row {line}: {e}')
                    result={'count':count}
                else: return self.respond(404,{'error':'Not found.'})
                c.commit(); return self.respond(200,result)
        except PermissionError as e: return self.respond(403,{'error':str(e)})
        except (ValueError,TypeError,OverflowError) as e: return self.respond(400,{'error':str(e)})
        except sqlite3.IntegrityError: return self.respond(409,{'error':'Duplicate email or external lead ID, or invalid reference.'})
        except Exception as e:
            self.log_error('%s',type(e).__name__); return self.respond(500,{'error':'Unexpected server error.'})

if __name__=='__main__':
    initialize(); host=os.environ.get('CRM_HOST','127.0.0.1'); port=int(os.environ.get('PORT','8000')); print(f'Buildline CRM at http://{host}:{port}',flush=True); ThreadingHTTPServer((host,port),Handler).serve_forever()
