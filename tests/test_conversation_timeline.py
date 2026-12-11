import tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
from src.application import chat

class TimelineTests(unittest.TestCase):
 def test_two_progress_replies_precede_completion_after_restart(self):
  with tempfile.TemporaryDirectory() as d,patch.object(chat,'PROJECT_ROOT',Path(d)),patch.object(chat,'_client',return_value=None):
   session=chat.create_chat();started=threading.Event();release=threading.Event();errors=[]
   def slow(messages):started.set();release.wait(5);return 'Delivery ready'
   def work():
    try:session.respond('Build page',slow,'system',message_id='build')
    except Exception as exc:errors.append(exc)
   t=threading.Thread(target=work);t.start();self.assertTrue(started.wait(1))
   try:
    for i in range(2):chat.resume_chat(session.session_id).respond('Progress '+str(i),lambda _: 'Still working','system',message_id='p'+str(i))
   finally:release.set();t.join(6)
   self.assertEqual(errors,[])
   restored=chat.resume_chat(session.session_id)
   expected=['Build page','Progress 0','Still working','Progress 1','Still working','Delivery ready']
   self.assertEqual([m['content'] for m in restored.history()],expected)
   before=restored.history()
   self.assertEqual(restored.respond('Build page',lambda _:self.fail('duplicate execution'),'system',message_id='build'),'Delivery ready')
   self.assertEqual(restored.history(),before)
   self.assertEqual(len({m['id'] for m in before}),6)
   self.assertEqual([m['sequence'] for m in before],list(range(6)))

 def test_clear_removes_timeline(self):
  with tempfile.TemporaryDirectory() as d,patch.object(chat,'PROJECT_ROOT',Path(d)),patch.object(chat,'_client',return_value=None):
   s=chat.create_chat();s.respond('Hello',lambda _: 'Hi','system');s.clear();self.assertEqual(s.history(),[])
