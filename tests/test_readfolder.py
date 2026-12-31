# Az eml2str.py mbox-olvasojanak (readfolder) tesztjei: a levelhatarok, a megallas es a folytatas, itt osszerakott leveleken.
# Futtatas a repo gyokerebol: python3 -m unittest discover tests
import os,sys,tempfile,unittest
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),".."))
from eml2str import readfolder

MAILS=[b"From sender@example.test Mon Jan 1 00:00:00 2024\nSubject: one\n\nFirst body\n",
       b"From sender@example.test Mon Jan 1 00:01:00 2024\r\nSubject: two\r\n\r\nSecond body\r\n",   # CRLF sorvegekkel
       b"From sender@example.test Mon Jan 1 00:02:00 2024\nSubject: three\n\n>From quoted body\n"]
SIZE=sum(map(len,MAILS))

class TestReadfolder(unittest.TestCase):
    def folder(self,data=b"".join(MAILS)):  # a levelek egy ideiglenes fajlban, az elejere allva; a teszt vegen torlodik
        f=tempfile.TemporaryFile()
        self.addCleanup(f.close)
        f.write(data); f.flush(); f.seek(0)
        return f

    def test_only_literal_false_stops(self):  # csak a False allitja meg az olvasast, a None / True / 0 nem
        for answer in (None,True,0):
            with self.subTest(answer=answer):
                f=self.folder(); seen=[]
                def callback(headers,raw):
                    seen.append(raw)
                    return answer
                end=readfolder(f,callback,getraw=True)
                self.assertEqual(MAILS,seen)
                self.assertEqual(SIZE,end)
                self.assertEqual(SIZE,f.tell())

    def test_stop_and_resume_in_raw_and_size_modes(self):  # megallas utan a kovetkezo hivas a kovetkezo levellel folytatja
        for getraw in (True,False):  # getraw nelkul a level helyett a merete jon
            with self.subTest(getraw=getraw):
                f=self.folder(); seen=[]
                def callback(headers,raw):
                    seen.append((headers["_fpos"],raw))
                    return False
                pos=0
                for mail in MAILS:
                    end=readfolder(f,callback,getraw=getraw)
                    self.assertEqual((pos,mail if getraw else len(mail)),seen[-1])
                    pos+=len(mail)
                    self.assertEqual(pos,end)
                    self.assertEqual(pos,f.tell())
                self.assertEqual(3,len(seen))
                self.assertEqual(pos,readfolder(f,callback,getraw=getraw))  # a fajl vegen mar nincs mit olvasni
                self.assertEqual(3,len(seen))

    def test_from_line_in_body_does_not_split(self):
        body=b"Text\nFrom Seville, by train\nmore text\n\nFrom here:\nhttp://example.test/\n\nFrom now on\n\nFrom x\nFrom y\nend\n"
        first=b"From sender@example.test Mon Jan 1 00:00:00 2024\nSubject: one\n\n"+body
        for tail in (MAILS[1],b"From sender@example.test Mon Jan 1 00:01:00 2024\n"):  # egesz level / epp most irjak a vegere
            with self.subTest(tail=tail):
                seen=[]
                readfolder(self.folder(first+tail),lambda headers,raw: seen.append(raw),getraw=True)
                self.assertEqual([first,tail],seen)

if __name__=="__main__":
    unittest.main()
