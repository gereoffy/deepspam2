# Az eml2str.py szovegkinyeresenek tesztjei: a fejlecek es kodlapok dekodolasa, a level szovegenek kivalasztasa, naptar, docx.
# (A html2text tesztjei nem itt vannak.) Futtatas a repo gyokerebol: python3 -m unittest discover tests
import io,os,sys,unittest,zipfile
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),".."))
from eml2str import eml2str,hdrdecode4,decode_from,safe_decode,charset_name,fix_chars,fix_mojibake,is_utf8_mixed,decode_payload,remove_spamtag

HU="árvíztűrő tükörfúrógép"

def text(head,body=""):
    return eml2str((head+"\n\n"+body).encode("utf-8"))

class TestHeaderDecoding(unittest.TestCase):
    def test_encoded_words(self):
        for header,expected in (
                ("plain","plain"),
                ("=?UTF-8?Q?sz=C3=A1mla_1?=","számla 1"),
                ("=?utf-8?b?c3rDoW1sYQ==?=","számla"),
                ("=?utf-8?b?c3rDoW1sYQ?=","számla"),                             # hianyzo padding
                ("=?iso-8859-2?Q?t=FBr=F5?=","tűrő"),
                ("=?UTF-8*hu?Q?=C3=A9?=","é"),                                    # RFC 2231 nyelvjeloles
                ("=?UTF-8?Q?a?= =?UTF-8?Q?b?=","ab"),                             # a kodolt szavak kozti szokoz nem szamit
                ("Re: =?UTF-8?Q?a?= b","Re: a b"),
                ("=?UTF-8?Q?=D0?= =?UTF-8?Q?=B6?=","ж"),                          # karakter kozepen kettevagva
                ("=?no-such-charset?Q?=C3=A9?=","é")):
            with self.subTest(header=header): self.assertEqual(expected,hdrdecode4(header))

    def test_raw_8bit_header(self):
        self.assertEqual("számla",hdrdecode4("számla".encode("utf-8")))
        self.assertEqual("számla",hdrdecode4("számla".encode("iso-8859-2")))

    def test_from(self):
        for header,expected in (
                ("a@example.com",("a@example.com","")),
                ("John Doe <a@example.com>",("a@example.com","John Doe")),
                ('"Doe, John" <a@example.com>',("a@example.com","Doe, John")),
                ("a@example.com (John Doe)",("a@example.com","(John Doe)")),
                ("=?UTF-8?Q?J=C3=B3zsef?= <a@example.com>",("a@example.com","József")),
                ("no address",("","no address"))):
            with self.subTest(header=header): self.assertEqual(expected,decode_from(header))

    def test_from_with_many_backslashes_is_fast(self):
        decode_from('"'+"\\"*5000)  # exponencialis visszalepesnel nem erne veget

    def test_subject(self):
        self.assertEqual((" first","x"),eml2str(b"Subject: \nSubject: first\nSubject: second\n\nx",True))
        self.assertEqual("x",eml2str(b"Subject: first\n\nx"))
        self.assertEqual(" offer",remove_spamtag("[SPAM] offer"))

class TestCharsets(unittest.TestCase):
    def test_declared_charset(self):
        for charset in ("utf-8","iso-8859-2","windows-1250","x-cp1250","ISO88592","cp852","utf-16","utf-7"):
            with self.subTest(charset=charset):
                data=HU.encode({"x-cp1250":"cp1250","ISO88592":"iso-8859-2","utf-16":"utf-16-le"}.get(charset,charset))
                self.assertEqual(HU,safe_decode(data,charset_name(charset)))

    def test_utf8_with_a_wrong_label(self):
        for charset in ("iso-8859-1","iso-8859-2","windows-1252","us-ascii","no-such-charset","base64"):
            with self.subTest(charset=charset): self.assertEqual(HU,safe_decode(HU.encode("utf-8"),charset_name(charset)))

    def test_utf8_text_with_a_latin_footer(self):
        for charset in ("iso-8859-2","windows-1250"):
            with self.subTest(charset=charset):
                self.assertEqual(HU+" tűr",safe_decode(HU.encode("utf-8")+" tűr".encode("iso-8859-2"),charset))

    def test_cyrillic_label_is_not_trusted(self):
        self.assertEqual("Привет мир",safe_decode("Привет мир".encode("cp1251"),"windows-1251"))
        self.assertEqual("año Grüße",safe_decode("año Grüße".encode("cp1252"),"windows-1251"))

    def test_other_languages(self):
        for charset,label,s in (("cp932","shift_jis","日本語"),("iso-2022-jp","iso-2022-jp","日本語"),("gbk","gb2312","中文字"),
                                ("big5hkscs","big5","中文字"),("cp949","ks_c_5601-1987","한국어"),("koi8-r","koi8-r","Привет")):
            with self.subTest(label=label): self.assertEqual(s,safe_decode(s.encode(charset),charset_name(label)))

    def test_surrogate_pairs_in_utf8(self):
        self.assertEqual("a😀b",safe_decode(b"a\xed\xa0\xbd\xed\xb8\x80b","utf-8"))

    def test_mixed_utf8_detector(self):
        self.assertTrue(is_utf8_mixed("áéőű".encode("utf-8"),4))
        self.assertFalse(is_utf8_mixed("áéő".encode("utf-8"),4))
        self.assertFalse(is_utf8_mixed("àçñΩЖ".encode("utf-8")*4,1))

    def test_character_fixes(self):
        self.assertEqual("ő ű Ő Ű",fix_chars("õ û Õ Û"))                          # latin1 a latin2 helyett
        self.assertEqual("a b",fix_chars("a"+chr(0xa0)+"b"))
        self.assertEqual("viagra",fix_chars("via"+chr(0x200b)+"gr"+chr(0xad)+"a"))  # lathatatlan karakterek
        self.assertEqual("“x”",fix_chars(chr(0x93)+"x"+chr(0x94)))

    def test_mojibake(self):
        for charset in ("latin-1","cp1252","cp1250"):
            with self.subTest(charset=charset): self.assertEqual("váró",fix_mojibake("váró".encode("utf-8").decode(charset)))
        self.assertEqual("it’s",fix_mojibake("it’s".encode("utf-8").decode("cp1252")))
        self.assertEqual(HU,fix_mojibake(HU))

class TestTextSelection(unittest.TestCase):
    def mail(self,sub,*parts):
        return text("Content-Type: multipart/%s; boundary=x"%sub,"".join("--x\n%s\n"%p for p in parts)+"--x--\n").strip()

    def test_mixed_and_alternative(self):
        first="Content-Type: text/plain\n\nfirst text"
        self.assertEqual("first text",self.mail("mixed",first,"Content-Type: text/plain\n\na later footer"))
        self.assertEqual("a later version",self.mail("alternative",first,"Content-Type: text/plain\n\na later version"))
        self.assertEqual("html version of the text",self.mail("alternative",first,"Content-Type: text/html\n\n<p>html version of the text</p>"))
        long=("long "*120).strip()
        self.assertEqual(long,self.mail("mixed",first,"Content-Type: text/plain\n\n"+long))

    def test_empty_html_does_not_replace_the_text(self):
        self.assertEqual("first text",self.mail("alternative","Content-Type: text/plain\n\nfirst text","Content-Type: text/html\n\n<img src='a.png'>&nbsp;"+"* "*20))

    def test_attached_text_is_used_only_without_a_body(self):
        attached="Content-Type: text/plain\nContent-Disposition: attachment\n\nattached"
        self.assertEqual("attached",self.mail("mixed","Content-Type: text/plain\n\n   ",attached))
        self.assertEqual("body",self.mail("mixed","Content-Type: text/plain\n\nbody",attached))

    def test_text_of_broken_mails(self):
        part="--x\nContent-Type: text/plain\n\nbody\n--x--\n"
        for head,body in (("X-A: b",part),("Content-Type: multipart/mixed",part),("Content-Type: multipart/mixed; boundary=bad",part),
                          ('Content-Type: multipart/mixed boundary="x"',part),
                          ("Content-Type: multipart/mixed; boundary=x",part+"\n--yy--\n"),
                          ("Content-Type: multipart/mixed; boundary=x","--x\nbody\n--x--\n"),
                          ("Content-Type: multipart/mixed; boundary=x","--x\nContent-Type: text/plain\nbody\n--x--\n"),
                          ("Content-Type: multipart/mixed; boundary=x","--x\nX-A: b\n\nContent-Type: text/html\n\n<b>body</b>\n--x--\n")):
            with self.subTest(head=head,body=body): self.assertEqual("body",text(head,body).strip())

    def test_undeclared_encoding_and_wrong_type(self):
        plain="Content-Type: text/plain"
        self.assertEqual("hello world, hello world!",text(plain,"aGVsbG8gd29ybGQsIGhlbGxvIHdvcmxkIQ==\n"))
        self.assertEqual("a = b = c = d, árvízt",text(plain,"a =3D b =3D c =3D d, =C3=A1rv=C3=ADz=\nt"))
        self.assertEqual("tűrő",text(plain+"\nContent-Transfer-Encoding: quoted-printable","t=171r=151"))  # 3 jegyu kod
        self.assertEqual("",text(plain,"%PDF-1.4 x"))
        self.assertEqual("",text(plain,"UEsDBAABAgMEBQYHCAkKCwwNDg8QERITFBUWFxgZGhsc\nHR4f"))              # binaris adat
        self.assertEqual("rtf text",text(plain,r"{\rtf1 rtf text}"))

    def test_mail_without_text(self):
        for msg in (b"",b"\n",b"Subject: x\n\n",b"Content-Type: image/png\n\nx"):
            with self.subTest(msg=msg): self.assertEqual("",eml2str(msg))

class TestCalendar(unittest.TestCase):
    def check(self,data,expected):
        for ctyp in ("text/calendar","application/ics"):
            for nl in ("\n","\r\n"):
                with self.subTest(data=data,ctyp=ctyp,nl=nl): self.assertEqual(expected,decode_payload(data.replace("\n",nl).encode("utf-8"),ctyp))

    def test_description_and_summary(self):
        self.check("SUMMARY:title\nDESCRIPTION:text","text")
        self.check("DESCRIPTION: \nSUMMARY:title","title")
        self.check("BEGIN:VALARM\nDESCRIPTION:Reminder\nEND:VALARM\nSUMMARY:title","title")
        self.check("DESCRIPTION;LANGUAGE=hu-HU:számla","számla")
        self.check('DESCRIPTION;ALTREP="cid:a:b":text',"text")
        self.check("X-ALT-DESC;FMTTYPE=text/html:<b>text</b>","text")
        self.check("DESCRIPTION:one \n two","one two")                            # hajtott sor

    def test_malformed_fields(self):
        self.check("DESCRIPTION\nDESCRIPTION:valid","valid")
        self.check("DESCRIPTION","")

    def test_escapes_are_decoded_once(self):
        for value,expected in ((r"one\nnext","one\nnext"),(r"one\Nnext","one\nnext"),(r"one\\nnext",r"one\nnext"),
                               (r"C:\\new\\notes.txt",r"C:\new\notes.txt"),(r"one\,two\;three","one,two;three"),(r"a\tb",r"a\tb")):
            self.check("DESCRIPTION:"+value,expected)

class TestDocx(unittest.TestCase):
    CTYP="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    def test_text(self):
        f=io.BytesIO()
        with zipfile.ZipFile(f,"w") as z:
            z.writestr("word/document.xml",'<?xml version="1.0"?><w:document><w:body><w:p><w:r><w:t>számla</w:t></w:r></w:p>'
                '<w:p><w:r><w:t xml:space="preserve">a &amp; </w:t><w:t>b</w:t></w:r></w:p></w:body></w:document>')
        self.assertEqual("számla\na & b",decode_payload(f.getvalue(),self.CTYP).strip())

    def test_broken_file_does_not_raise(self):
        self.assertIsInstance(decode_payload(b"PK\3\4 broken",self.CTYP),str)

if __name__=="__main__":
    unittest.main()
