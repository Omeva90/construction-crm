import os,tempfile,threading,unittest,json,urllib.request,urllib.error,http.cookiejar
from pathlib import Path
import app

class Client:
    def __init__(self,base):
        self.base=base; self.opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())); self.csrf=''
    def req(self,path,method='GET',data=None,expected=200):
        r=urllib.request.Request(self.base+'/api/'+path,data=json.dumps(data).encode() if data is not None else None,method=method,headers={'Content-Type':'application/json','X-CSRF-Token':self.csrf})
        try: response=self.opener.open(r); code=response.status
        except urllib.error.HTTPError as e: response=e;code=e.code
        obj=json.load(response); assert code==expected,(code,expected,obj);return obj
    def login(self,email,p): self.csrf=self.req('login','POST',{'email':email,'password':p})['csrf']; return self
class CRMTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(); app.DB=Path(cls.temp.name)/'db.sqlite3';os.environ['CRM_ADMIN_PASSWORD']='TestingPassword123!';os.environ.pop('CRM_DEMO',None);app.initialize();cls.server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler);threading.Thread(target=cls.server.serve_forever,daemon=True).start();cls.base='http://127.0.0.1:'+str(cls.server.server_port)
    @classmethod
    def tearDownClass(cls): cls.server.shutdown();cls.server.server_close();cls.temp.cleanup()
    def test_workflow(self):
        a=Client(self.base);a.req('state',expected=401);a.login('owner@buildline.local','TestingPassword123!');
        def add(email,branch,role='sales'):return a.req('users','POST',dict(name=email.split('@')[0],email=email,password='TestingPassword123!',role=role,branch=branch,target=100000,commission=10))['id']
        uid=add('rep@example.com','Sacramento'); other=add('other@example.com','Los Angeles'); manager=add('manager@example.com','Sacramento','manager');r=Client(self.base).login('rep@example.com','TestingPassword123!');m=Client(self.base).login('manager@example.com','TestingPassword123!')
        base=dict(customer='Customer A',product='Roofing',owner_id=uid,branch='Sacramento',received_date=app.today(),status='Sold',estimate=30000,contract=25000,signed_date=app.today())
        lid=r.req('leads','POST',base)['id']; private=a.req('leads','POST',dict(base,customer='Other secret customer',owner_id=other,branch='Los Angeles'))['id'];s=r.req('state');self.assertEqual(len(s['leads']),1);self.assertEqual(len(s['metrics_projects']),2);self.assertNotIn('Other secret customer',json.dumps(s));pid=s['projects'][0]['id'];self.assertNotIn('cost_cents',s['projects'][0]);r.req('leads/'+str(private),'PUT',base,expected=403);m.req('leads/'+str(private),'PUT',base,expected=403);r.req('users','POST',{},expected=403);r.req('import','POST',{'csv':'customer,product\nA,Roof'},expected=403)
        r.req('projects/'+str(pid),'PUT',dict(notes='Updated',contract=1,stage='Cancelled'));self.assertEqual(r.req('state')['projects'][0]['contract_cents'],2500000)
        a.req('projects/'+str(pid),'PUT',dict(contract=26000,collected=10000,cost=12000,stage='Cancelled',signed_date=app.today()));s=a.req('state');self.assertEqual(next(x for x in s['leads'] if x['id']==lid)['status'],'Cancelled');self.assertEqual(next(x for x in s['projects'] if x['id']==pid)['contract_cents'],2600000)
        csv='external_id,customer,product,branch,owner_email,status\nABC,Imported,Roofing,Sacramento,rep@example.com,New';self.assertEqual(a.req('import','POST',{'csv':csv})['count'],1);a.req('import','POST',{'csv':csv.replace('Imported','Updated')});self.assertEqual(len([x for x in a.req('state')['leads'] if x['external_id']=='ABC']),1);a.req('import','POST',{'csv':csv+'\nBAD,,Roofing,Sacramento,rep@example.com,New'},expected=400);self.assertFalse(any(x['external_id']=='BAD' for x in a.req('state')['leads']))
        rep=next(x for x in a.req('state')['team'] if x['id']==uid);a.req('users/'+str(uid),'PUT',dict(rep,active=False,target=100000,commission=10));r.req('state',expected=401);self.assertTrue(any(x['id']==lid for x in a.req('state')['leads']));a.req('logout','POST',{});a.req('state',expected=401)
if __name__=='__main__':unittest.main()
