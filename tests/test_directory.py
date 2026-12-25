import unittest, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import directory as d

class Directory(unittest.TestCase):
    def test_directory(self):
        items=[dict(slug=str(i),name='Twin',operator='Example',category='BOT',userAgentPatterns=[]) for i in range(10)]
        bots=d.fetch(lambda path,params:{'bots':items})
        start=d.project(bots,{},'2026-12-24')
        self.assertEqual(10,len(set(x['name'] for x in start['entries'])))
        items[1]['userAgentPatterns']=['test-UA']
        del bots['9']
        nxt=d.project(bots,start,'2026-12-25')
        self.assertEqual(nxt['entries'][1]['changed'],'2026-12-25')
        self.assertEqual(nxt['entries'][0]['changed'],'2026-12-24')
        self.assertEqual(nxt['entries'][1]['first'],'2026-12-24')
        self.assertEqual(nxt['removed'][0]['id'],'9')
        self.assertNotIn('test-UA',str(nxt))
        with self.assertRaises(ValueError):d.fetch(lambda *args:{'bots':[items[0],items[0]]})
        with self.assertRaises(ValueError):d.project({},start,'2026-12-25')
