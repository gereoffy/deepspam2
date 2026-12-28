# A tnef_mini.py (winmail.dat) es az eml2str.py TNEF kezelesenek tesztjei, itt osszerakott TNEF adatokon.
# Futtatas a repo gyokerebol: python3 -m unittest discover tests
import os,struct,sys,unittest
from unittest.mock import patch
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),".."))
import eml2str as E
from tnef_mini import parse_tnef_body,decompress_rtf

MESSAGE,ATTACHMENT=1,2
STRING,UNICODE,INT,BINARY,OBJECT,SHORT=0x1e,0x1f,3,0x102,0xd,2

def attribute(level,name,data):
    return struct.pack("<BHHI",level,name,6,len(data))+data+struct.pack("<H",sum(data)&0xffff)
def prop(tag,typ,value):  # egy MAPI property
    head=struct.pack("<HH",typ,tag)
    if typ==INT: return head+struct.pack("<I",value)
    if typ==SHORT: return head+struct.pack("<HH",value,0)
    return head+struct.pack("<II",1,len(value))+value+b"\0"*(-len(value)%4)
def props(*p): return struct.pack("<I",len(p))+b"".join(p)
def tnef(*attributes): return struct.pack("<IH",0x223e9f78,1)+b"".join(attributes)
def mapi(*p): return attribute(MESSAGE,0x9003,props(*p))
def mela(rtf): return struct.pack("<II4sI",len(rtf)+12,len(rtf),b"MELA",0)+rtf    # tomoritetlen RTF
def lzfu(rtf):
    # LZFu: a {\rtf1\ansi az elore feltoltott szotarbol jon (hivatkozas), a tobbi betunkent, a vegen a zaro hivatkozas
    start=b"{\\rtf1\\ansi"
    assert rtf.startswith(start)
    tokens=[(1,struct.pack(">H",len(start)-2))]+[(0,bytes([c])) for c in rtf[len(start):]]+[(1,struct.pack(">H",(207+len(rtf))<<4))]
    out=b""
    for i in range(0,len(tokens),8):
        t=tokens[i:i+8]
        out+=bytes([sum(f<<k for k,(f,_) in enumerate(t))])+b"".join(d for _,d in t)
    return struct.pack("<II4sI",len(out)+12,len(rtf),b"LZFu",0)+out

RTF=br"{\rtf1\ansi\ansicpg1250 sz\'e1mla}"

class TestBody(unittest.TestCase):
    def test_not_tnef(self):
        for data in (b"",b"x",b"garbage, not a TNEF"): self.assertIsNone(parse_tnef_body(data))

    def test_plain_body(self):
        self.assertEqual("text",parse_tnef_body(tnef(attribute(MESSAGE,0x800c,b"text\0")))["body"])
        self.assertEqual("számla",parse_tnef_body(tnef(attribute(MESSAGE,0x9007,struct.pack("<II",852,0)),attribute(MESSAGE,0x800c,"számla\0".encode("cp852"))))["body"])
        self.assertEqual("számla",parse_tnef_body(tnef(mapi(prop(0x1000,UNICODE,"számla\0".encode("utf-16-le")))))["body"])

    def test_html_body_with_codepage(self):
        html="<p>számlő</p>"
        body=prop(0x1013,BINARY,html.encode("cp1250")+b"\0")
        cp=prop(0x3fde,INT,1250)
        for p in ((body,cp),(cp,body)):  # a kodlap a szoveg utan is johet
            out=parse_tnef_body(tnef(mapi(*p)))
            self.assertEqual((html,"cp1250"),(out["htmlbody"],out["codepage"]))

    def test_other_properties_are_skipped(self):
        named=struct.pack("<HH",INT,0x8001)+b"G"*16+struct.pack("<III",0,5,7)                 # GUID-os property, szammal
        named2=struct.pack("<HH",INT,0x8002)+b"G"*16+struct.pack("<II",1,6)+b"abcdef\0\0"+struct.pack("<I",7)   # nevvel
        multi=struct.pack("<HHI",INT|0x1000,0x6001,2)+struct.pack("<II",1,2)
        out=parse_tnef_body(tnef(mapi(prop(0x1a,SHORT,1),prop(0x37,STRING,b"abc\0"),named,named2,multi,prop(0x1000,STRING,b"text\0"))))
        self.assertEqual("text",out["body"])

    def test_compressed_rtf(self):
        for pack in (mela,lzfu):
            with self.subTest(pack=pack.__name__):
                self.assertEqual(RTF,decompress_rtf(pack(RTF)))
                self.assertEqual(RTF,parse_tnef_body(tnef(mapi(prop(0x1009,BINARY,pack(RTF)))))["rtfbody"])
        self.assertIsNone(parse_tnef_body(tnef(mapi(prop(0x1009,BINARY,b"broken"))))["rtfbody"])

    def test_truncated_data_does_not_raise(self):
        data=tnef(mapi(prop(0x1000,STRING,b"text\0"),prop(0x1009,BINARY,lzfu(RTF))),*ATTACHED)
        for i in range(len(data)): parse_tnef_body(data[:i],attachments=True)

    def test_damaged_attribute_is_skipped(self):
        bad=bytearray(attribute(MESSAGE,0x8004,b"subject"))
        bad[5:9]=struct.pack("<I",3)  # hibas hossz
        self.assertEqual("text",parse_tnef_body(tnef(bytes(bad),mapi(prop(0x1000,STRING,b"text\0"))))["body"])

ATTACHED=(attribute(ATTACHMENT,0x9002,b"\0"*14),attribute(ATTACHMENT,0x8010,b"LONGNA~1.EXE\0"),attribute(ATTACHMENT,0x800f,b"MZ data"),
          attribute(ATTACHMENT,0x9005,props(prop(0x3707,UNICODE,"hosszú név.exe\0".encode("utf-16-le")))),
          attribute(ATTACHMENT,0x9002,b"\0"*14),attribute(ATTACHMENT,0x8010,b"b.txt\0"),attribute(ATTACHMENT,0x800f,b"second"))

class TestAttachments(unittest.TestCase):
    def test_attachments(self):
        self.assertEqual([{"name":"hosszú név.exe","data":b"MZ data"},{"name":"b.txt","data":b"second"}],
                         parse_tnef_body(tnef(*ATTACHED),attachments=True)["attachments"])
        self.assertEqual([],parse_tnef_body(tnef(*ATTACHED))["attachments"])

    def test_embedded_object(self):
        inner=tnef(mapi(prop(0x1000,STRING,b"inner\0")))
        a=attribute(ATTACHMENT,0x9002,b"\0"*14),attribute(ATTACHMENT,0x9005,props(prop(0x3001,STRING,b"msg\0"),prop(0x3701,OBJECT,b"I"*16+inner)))
        att,=parse_tnef_body(tnef(*a),attachments=True)["attachments"]
        self.assertEqual("msg",att["name"])
        self.assertEqual("inner",parse_tnef_body(att["data"])["body"])

class TestMail(unittest.TestCase):
    def text(self,data):
        with patch.object(E,"rtf_support",False):  # a beepitett RTF kinyerovel, akkor is, ha van striprtf
            return E.eml2str(b"Content-Type: application/ms-tnef; name=winmail.dat\nContent-Transfer-Encoding: binary\n\n"+data)

    def test_text_of_the_mail(self):
        html=prop(0x1013,BINARY,b"<p>hello</p>\0")
        rtf=prop(0x1009,BINARY,lzfu(RTF))
        self.assertEqual("hello",self.text(tnef(mapi(html))))
        self.assertEqual("számla",self.text(tnef(mapi(rtf))))
        self.assertEqual("hello",self.text(tnef(mapi(rtf,html))))     # a html elsobbseget kap
        self.assertEqual("",self.text(tnef(*ATTACHED)))                 # csak csatolmany van benne
        self.assertEqual("",self.text(b"garbage"))

if __name__=="__main__":
    unittest.main()
