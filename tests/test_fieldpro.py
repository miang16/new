import unittest, tempfile, os, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server as s
class Core(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();s.DB=os.path.join(self.tmp.name,'test.sqlite');s.init();self.c=s.db();self.tech=self.c.execute('SELECT * FROM users WHERE id=2').fetchone();self.admin=self.c.execute('SELECT * FROM users WHERE id=1').fetchone();self.t=s.now()
 def tearDown(self):self.c.close();self.tmp.cleanup()
 def call(self,user,path,b,t=None):return s.dispatch(self.c,user,'/api/'+path,b,self.t if t is None else t)
 def test_finance(self):
  b={'request_id':'i1','complaint':'C1','items':[{'name':'Shock','qty':1,'price':3000}],'visit':500,'home':200,'payment':'Cash'}
  i=self.call(self.tech,'invoice',b);self.assertEqual(i['total'],370000);self.assertEqual(self.call(self.tech,'invoice',b)['id'],i['id']);
  for n,a in [('Petrol',500),('Shock',3000),('Food',200)]:self.call(self.tech,'expense',{'request_id':n,'name':n,'amount':a})
  d=s.summary(self.c,s.day(self.t),s.day(self.t),2)[0];self.assertEqual(d['expenses'],370000);self.assertEqual(d['balance'],370000)
  self.call(self.admin,'expense/review',{'id':1,'status':'Approved'});self.call(self.admin,'settlement',{'user_id':2,'amount':1000});d=s.summary(self.c,s.day(self.t),s.day(self.t),2)[0];self.assertEqual(d['outstanding'],220000)
  with self.assertRaises(PermissionError):self.call(self.tech,'expense/review',{'id':2,'status':'Approved'})
 def test_tracking(self):
  with self.assertRaises(ValueError):self.call(self.tech,'track',{'status':'gps_disabled'})
  self.call(self.tech,'duty/start',{});b={'status':'location','lat':31.45,'lon':74.30,'accuracy':4}
  for t in range(self.t,self.t+1801,10):self.call(self.tech,'track',b,t)
  self.assertEqual(self.c.execute('SELECT COUNT(*) FROM visits').fetchone()[0],1)
  self.call(self.admin,'zone/add',{'name':'ESC','lat':31.45,'lon':74.30,'radius':10})
  before=self.c.execute('SELECT COUNT(*) FROM points').fetchone()[0];self.assertEqual(self.call(self.tech,'track',b,self.t+1810)['status'],'safe');self.assertEqual(self.c.execute('SELECT COUNT(*) FROM points').fetchone()[0],before);self.assertIsNone(self.c.execute('SELECT lat FROM duty WHERE user_id=2').fetchone()[0]);self.assertIsNotNone(self.c.execute('SELECT departure FROM visits').fetchone()[0]);
  self.call(self.tech,'track',{'status':'gps_disabled'},self.t+1820);self.assertEqual(self.c.execute("SELECT COUNT(*) FROM alerts WHERE kind='gps_disabled'").fetchone()[0],1);s.maintain(self.c,self.t+1911);self.assertEqual(self.c.execute('SELECT status FROM duty').fetchone()[0],'offline');self.call(self.tech,'duty/end',{},self.t+1920);self.assertEqual(self.c.execute('SELECT status FROM duty').fetchone()[0],'off')
 def test_uncertain_and_gap(self):
  self.call(self.tech,'duty/start',{});b={'status':'location','lat':31.45,'lon':74.30,'accuracy':20};self.assertEqual(self.call(self.tech,'track',b)['status'],'approximate');b['accuracy']=3;self.call(self.tech,'track',b);self.call(self.tech,'track',b,self.t+1800);self.assertEqual(self.c.execute('SELECT COUNT(*) FROM visits').fetchone()[0],0)
 def test_isolation(self):
  self.call(self.tech,'expense',{'name':'Petrol','amount':500,'request_id':'1'});other=self.c.execute('SELECT * FROM users WHERE id=3').fetchone();self.assertEqual(self.call(other,'data',{})['expenses'],[])
if __name__=='__main__':unittest.main()
