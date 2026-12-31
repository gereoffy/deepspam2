# Az eml2str.py be nem jelentett quoted-printable kezelesenek tesztjei: a felismeres jelei es kuszobei (qp_detect), a kevert reszek
# nyers darabjait kimelo dekodolo (qp_decode), es a ketto egyutt (undo_transfer, eml2str).
# Futtatas a repo gyokerebol: python3 -m unittest discover tests
import os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),".."))
from eml2str import eml2str,qp_detect,qp_decode,undo_transfer

HU="árvíztűrő tükörfúrógép"
RAW=b'<p class="a">'                       # nyers (nem kodolt) HTML: az ilyen = jel miatt a resz nem szabalyos QP
EQ3=b"a =3D b =3D c =3D d"                 # eros jel: 3 db =3D
SOFT=b"soft line=\nbreaks in=\nthe text"   # gyenge jel: 2 lagy sortores
BYTE=" é".encode("utf-8")                  # nyers 8 bites bajtok

def qp(s):  # a nem ascii karakterek QP-kodolva
    return "".join(chr(b) if b<128 else "=%02X"%b for b in s.encode("utf-8")).encode("ascii")

# QP-kodolt torzs nyers HTML keretben, nyers URL-lel: a valodi levelek be nem jelentett QP-ja tobbnyire ilyen kevert
MIXED=b'<html><body style="width=device-width">\n<p class=3D"x">'+qp(HU)+b'</p>\n<a href="http://a.example/?id=95A1&x=3Dy">link</a> width=100\n</body></html>'

class TestQpDecode(unittest.TestCase):
    def check(self,*cases):  # (kodolt, elvart) parok
        for data,expected in cases:
            with self.subTest(data=data): self.assertEqual(expected,qp_decode(data))
    def same(self,*datas):   # amihez nem nyulhat
        for data in datas:
            with self.subTest(data=data): self.assertEqual(data,qp_decode(data))

    def test_codes(self):
        self.check((b"a=20b=3Dc=C3=A9d","a b=céd".encode("utf-8")),(b"t=09a=0Ab=0Dc",b"t\ta\nb\rc"),(b"x=3D=3Dy",b"x==y"),(b"=E9=80=FF",b"\xe9\x80\xff"))

    def test_code_of_a_control_character_letter_or_digit_stays(self):  # ilyet QP-kodolo nem ir: ez a nyers szoveg resze (width=100, height=30)
        self.same(b"width=100 height=30",b"x=00y=08z=1F",b"=7F",b"=30=39=41=5A=61=7A")
        self.check((b"=2F=3A=40=5B=60=7B=7E",b"/:@[`{~"))

    def test_every_code(self):  # a fenti szabaly mind a 256 kodra: a dekodolas vezerlokaraktert sosem hoz be
        for v in range(256):
            code=b"a=%02Xb"%v
            stays=(v<32 and v not in (9,10,13)) or v==127 or bytes((v,)).isalnum()
            with self.subTest(code=code): self.assertEqual(code if stays else b"a"+bytes((v,))+b"b",qp_decode(code))

    def test_start_of_a_url_parameter_value_stays(self):  # a nyers URL ?id=95A1 erteke nem kod; a =3D viszont az: kodolt szovegben a parameter = jele
        self.same(b"http://a.example/?id=95A1&x=C3y&amp;z=E9")
        self.check((b"http://a.example/?id=3Dab&amp;x=3Dcd",b"http://a.example/?id=ab&amp;x=cd"),
                   (b"an id=C3=A9",b"an id\xc3\xa9"))  # ? vagy & nelkul nem URL-parameter

    def test_invalid_codes_stay(self):  # kisbetus hexa, ervenytelen = jel
        self.same(b'width=device-width =c3=a9 ="x" a = b =G1 =3',b"end=")

    def test_soft_line_breaks(self):
        self.check((b"soft=\nbreak=\r\nend",b"softbreakend"),(b"=\nb",b"b"),(b"end=\n",b"end"),(b"a=E9=\nb",b"a\xe9b"),
                   (b'class=3D"name=\n"',b'class="name"'),              # idezojeles ertek vegen is az
                   (b"http://a.example/?x=\ny",b"http://a.example/?xy"))
        self.same(b"a==\nb",b"==\nb")                                     # a ==\n nem lagy sortores

class TestQpDetect(unittest.TestCase):
    def check(self,expected,*datas):
        for data in datas:
            with self.subTest(data=data[:80],length=len(data)): self.assertEqual(expected,qp_detect(data))

    def test_too_few_signs(self):
        self.check(False,b"no equal sign",b"a = b, c = d",b"x =3D y",b"a =3D b =3D c",b"a=3Db soft=\nbreak",b"caf=E9 =E0 la creme")

    def test_three_equal_sign_codes(self):  # eros jel: a resz tobbi darabja nyers is lehet (ervenytelen = jel, 8 bites bajt)
        self.check(True,EQ3,RAW+EQ3,EQ3+BYTE,b'<a href=3D"x" class=3D"y" id=3D"z" x="y">'+HU.encode("utf-8")+b"</a>",
                        RAW+EQ3+b" a=E9=E9 b=E9=E9 c=E9=E9")  # a tobbi kod nem ronthatja el
        self.check(False,b'<a href=3D"x" class=3D"y">'+HU.encode("utf-8")+b"</a>")

    def test_utf8_code_runs(self):  # eros jel: 3 ervenyes tobb bajtos utf-8 kodsor
        self.check(True,RAW+b"=C3=A1rv=C3=ADzt=C5=B1r")
        self.check(False,RAW+b"=C3=A1rv=C3=ADz =E9 =E9 ",     # csak 2 kodsor
                         RAW+b"a=E9=E9 b=E9=E9 c=E9=E9 ")     # 3 kodsor, de nem utf-8

    def test_accented_letter_inside_a_word(self):  # eros jel: 3 szobelseji ekezetes kod (cser=E9p), ha az = jelek legalabb 2%-a ilyen
        words=b"cser=E9p t=FCk f=FAr "
        self.check(True,RAW+words,words+b'a="b" '*147)         # 3 a 150-bol
        self.check(False,RAW+b"cser=E9p t=FCk f =FA r",         # csak 2 all szo belsejeben
                         words+b'a="b" '*148)                   # 3 a 151-bol

    def test_url_parameter_values_do_not_count(self):
        self.check(False,b"http://a.example/?x=3Dab&y=3Dcd&z=3Def",b"http://a.example/?q=E9p&r=FCk&s=F6r&t=95x",
                         b'<a href="http://a.example/?q=E9p&amp;r=FCk&amp;s=F6r">')
        for name,expected in ((b"midSig",False),(b"trk_email.id",False),(b"n"*64,False),(b"n"*65,True)):  # a nev legfeljebb 64 karakter
            self.check(expected,b"http://a.example/?a=1"+(b"&amp;"+name+b"=3Dab")*3)

    def test_embedded_raw_mail(self):  # visszapattano level: csak egy resze QP, igy az eros jel sem eleg, a resznek szabalyosnak kell lennie
        self.check(True,EQ3+BYTE,EQ3+b"\nReceived: from x")
        self.check(False,EQ3+BYTE+b"\nReceived: from x",EQ3+BYTE+b"\nReturn-Path: <a@example.com>",EQ3+BYTE+b" =?utf-8?B?eA==?=")

    def test_weak_signs_need_a_regular_part(self):  # 2 lagy sortores vagy 3 db 8 bites kod: csak akkor QP, ha a resz 7 bites es minden = jele ervenyes
        self.check(True,SOFT,SOFT.replace(b"\n",b"\r\n"),b"caf=E9 =E0 la cr=E8me",SOFT+b" =09")
        self.check(False,SOFT+BYTE,SOFT+b" a = b",SOFT+b" =c3",SOFT+b" =01",SOFT+b" =7F",b"caf=E9 =E0 la cr=E8me a = b")
        self.check(False,b"a==\nb==\nc==\nd",b"line one=\nline two=\n")  # nem lagy sortores: a ==\n, es ami utan nincs folytatosor

    def test_calendar_is_never_qp(self):  # ott a QP a tulajdonsagok sajat kodolasa
        for ctyp,expected in (("text/plain",True),("text/html",True),("text/calendar",False),("application/ics",False)):
            with self.subTest(ctyp=ctyp): self.assertEqual(expected,qp_detect(EQ3,ctyp))

class TestUndeclaredQp(unittest.TestCase):
    def test_mixed_part(self):  # csak a QP-kodolotol szarmazhato kodokat oldja fel, a nyers darabok maradnak
        self.assertEqual(b'<html><body style="width=device-width">\n<p class="x">'+HU.encode("utf-8")+b'</p>\n<a href="http://a.example/?id=95A1&x=y">link</a> width=100\n</body></html>',
                         undo_transfer(MIXED))

    def test_double_encoding(self):
        self.assertEqual("a = b = c = d, árvíz".encode("utf-8"),undo_transfer(b"a =3D3D b =3D3D c =3D3D d, =3DC3=3DA1rv=3DC3=3DADz"))

    def test_nothing_to_decode(self):
        for data in (b"a = b, c = d",b"x=3Dy",b"http://a.example/?x=3Dab&y=3Dcd&z=3Def"):
            with self.subTest(data=data): self.assertEqual(data,undo_transfer(data))
        self.assertEqual(EQ3,undo_transfer(EQ3,"text/calendar"))

    def test_text_of_the_mail(self):  # hianyzo vagy rossz Content-Transfer-Encoding mellett is
        for cte in ("","\nContent-Transfer-Encoding: 7bit","\nContent-Transfer-Encoding: 8bit","\nContent-Transfer-Encoding: utf-8"):
            with self.subTest(cte=cte): self.assertEqual(HU+"\n\nlink width=100",eml2str(("Content-Type: text/html"+cte+"\n\n").encode()+MIXED).strip())
        self.assertEqual("cserép tükör fúró tűrő",eml2str(b"Content-Type: text/plain; charset=iso-8859-2\n\ncser=E9p t=FCk=F6r f=FAr=F3 t=FBr=F5"))
        self.assertEqual("a =3D b =3D c =3D d",eml2str(b"Content-Type: text/calendar\n\nBEGIN:VCALENDAR\nDESCRIPTION:"+EQ3+b"\nEND:VCALENDAR"))

if __name__=="__main__":
    unittest.main()
