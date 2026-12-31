import unittest, tempfile, time, pathlib, threading
from unittest.mock import patch, Mock
import framefetch as f

class Queue(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        ctx=patch.multiple(f,DEST=pathlib.Path(d.name),jobs={})
        ctx.start()
        self.addCleanup(ctx.stop)
        self.j=dict(id='a'*16,vid='b'*11,title='test',choice='best',clip='',when=0,
                    live=False,state='Downloading',detail='',stop=threading.Event())
        f.jobs[self.j['id']]=self.j

    def test_restore(self):
        f.persist()
        f.jobs.clear()
        f.restore()
        self.assertEqual(f.jobs[self.j['id']]['state'],'Interrupted')

    def test_retry(self):
        self.j['stop']=Mock()
        self.j['stop'].wait.return_value=False
        with patch.object(f,'attempt',side_effect=lambda j,*a:j.update(state='Failed')) as attempt:
            f.worker(self.j)
            self.assertEqual(attempt.call_count,3)

    def test_pause(self):
        self.j['proc']=Mock(pid=123)
        self.j['proc'].poll.return_value=None
        with patch.object(f.os,'killpg') as kill:
            self.assertEqual(f.control(self.j,'pause')['state'],'Paused')
            self.assertEqual(f.control(self.j,'resume')['state'],'Downloading')
            self.assertEqual(kill.call_count,2)

    def test_cancel_schedule(self):
        self.j.update(when=time.time()+60)
        self.j['stop'].set()
        with patch.object(f,'attempt') as attempt:
            f.worker(self.j)
            attempt.assert_not_called()
            self.assertEqual(self.j['state'],'Cancelled')

    def test_live(self):
        self.j.update(live=True)
        with patch.object(f,'attempt',side_effect=lambda j,*a:j.update(state='Failed')) as attempt:
            f.worker(self.j)
            attempt.assert_called_once()

if __name__=='__main__':
    unittest.main()
