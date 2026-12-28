# Az eml2str.py MIME elemzojenek (parse_eml) tesztjei: a level reszekre bontasa, a hibas szerkezetek javitasa, a kodolasok,
# a csatolmanynevek es a hibapontok (_mime_errors). Futtatas a repo gyokerebol: python3 -m unittest discover tests
import base64,os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),".."))
from eml2str import parse_eml,get_payload,ct_param,parse_ctyp,qp_detect,undo_transfer,MAX_MIME_DEPTH

DATA=b"PK\3\4"+bytes(range(256))          # a csatolmany: minden bajt elofordul benne
B64=base64.encodebytes(DATA).decode()
TOP="From: a@example.com\nSubject: test\nMIME-Version: 1.0\n"
CTE="Content-Transfer-Encoding: base64\n"
TEXT="--BND\nContent-Type: text/plain\n\nhello\n\n"
BND='; boundary="BND"'

def attachment(cte=CTE,ctype="application/zip"):
    return '--BND\nContent-Type: %s; name="a.zip"\nContent-Disposition: attachment; filename="a.zip"\n%s\n%s\n--BND--\n'%(ctype,cte,B64)
def mixed(params=BND,cte=CTE,ctype="application/zip"):
    return TOP+"Content-Type: multipart/mixed"+params+"\n\n"+TEXT+attachment(cte,ctype)
def leaves(eml):
    if not eml["parts"]: return [eml]
    return [l for p in eml["parts"] for l in leaves(p)]

class MimeTestCase(unittest.TestCase):
    def parse(self,msg):
        return parse_eml(msg if isinstance(msg,bytes) else msg.encode("utf-8"),decode=True)
    def both_newlines(self,msg):  # LF es CRLF sorvegekkel is ugyanannak kell kijonnie
        for nl in ("\n","\r\n"):
            with self.subTest(newline=nl): yield self.parse(msg.replace("\n",nl))
    def check_errors(self,msg,*expected):
        for eml in self.both_newlines(msg): self.assertEqual(list(expected),eml["_mime_errors"])

class TestStructure(MimeTestCase):
    def test_well_formed_mail(self):
        for eml in self.both_newlines(mixed()):
            self.assertEqual("multipart/mixed",eml["ctyp"])
            text,att=eml["parts"]
            self.assertEqual(("text/plain",None,None),(text["ctyp"],text["disp"],text["name"]))
            self.assertEqual(b"hello",text["payload"].strip())
            self.assertEqual(("application/zip","attachment","a.zip","base64"),(att["ctyp"],att["disp"],att["name"],att["encoding"]))
            self.assertEqual(DATA,att["payload"])
            self.assertEqual([],eml["_mime_errors"])

    def test_positions_of_the_parts(self):
        msg=mixed().encode()
        eml=parse_eml(msg)
        self.assertEqual((0,len(msg)),eml["raw"])
        start,end=eml["parts"][0]["raw"]
        self.assertEqual(b"Content-Type: text/plain\n\nhello\n",msg[start:end])
        self.assertEqual(end-start,eml["parts"][0]["size"])
        self.assertEqual(len("Content-Type: text/plain\n\n"),eml["parts"][0]["hsize"])

    def test_nested_multipart(self):
        inner='Content-Type: multipart/alternative; boundary="IN"\n\n--IN\nContent-Type: text/plain\n\na\n--IN\nContent-Type: text/html\n\n<b>a</b>\n--IN--\n'
        for eml in self.both_newlines(TOP+"Content-Type: multipart/mixed"+BND+"\n\n--BND\n"+inner+attachment()):
            self.assertEqual(["text/plain","text/html","application/zip"],[l["ctyp"] for l in leaves(eml)])
            self.assertEqual(DATA,leaves(eml)[-1]["payload"])
            self.assertEqual([],eml["_mime_errors"])

    def test_boundary_that_is_the_prefix_of_another(self):
        inner='Content-Type: multipart/alternative; boundary="BND_alt"\n\n--BND_alt\nContent-Type: text/plain\n\na\n--BND_alt--\n'
        for eml in self.both_newlines(TOP+"Content-Type: multipart/mixed"+BND+"\n\n--BND\n"+inner+attachment()):
            self.assertEqual(["multipart/alternative","application/zip"],[p["ctyp"] for p in eml["parts"]])
            self.assertEqual([],eml["_mime_errors"])

    def test_attached_message(self):
        for cte in ("","7bit","8bit","binary"):
            with self.subTest(cte=cte):
                eml=self.parse("Content-Type: message/rfc822\nContent-Transfer-Encoding: %s\n\n%s"%(cte,mixed()))
                self.assertEqual(DATA,leaves(eml)[-1]["payload"])

    def test_encoded_attached_message_is_a_leaf(self):
        for cte,body in (("base64","U3ViamVjdDogaW5uZXINCg0KYm9keQ=="),("quoted-printable","Subject: inner=0D=0A=0D=0Abody")):
            with self.subTest(cte=cte):
                eml=self.parse("Content-Type: message/rfc822\nContent-Transfer-Encoding: %s\n\n%s"%(cte,body))
                self.assertEqual([],eml["parts"])
                self.assertEqual(b"Subject: inner\r\n\r\nbody",eml["payload"])

    def test_compatibility_text_is_skipped_but_other_text_is_not(self):
        head=TOP+"Content-Type: multipart/mixed"+BND+"\n\n"
        eml=self.parse(head+"This is a multi-part message in MIME format.\n\n"+TEXT+attachment())
        self.assertEqual(2,len(eml["parts"]))
        eml=self.parse(head+"Real text before the parts\n\n"+TEXT+attachment())
        self.assertEqual(3,len(eml["parts"]))
        self.assertIn(b"Real text",eml["parts"][0]["payload"])

    def test_text_after_the_closing_boundary(self):
        self.assertEqual(3,len(self.parse(mixed()+"\nfooter of a list\n")["parts"]))
        self.assertEqual(2,len(self.parse(mixed()+"\n--ND--\n")["parts"]))  # kobor masodik zarosor

    def test_deep_nesting(self):
        def nested(n): return TOP+"".join('Content-Type: multipart/mixed; boundary="b%d."\n\n--b%d.\n'%(i,i) for i in range(n))+"Content-Type: text/plain\n\nx\n"
        ok=self.parse(nested(MAX_MIME_DEPTH))
        self.assertNotIn((3,"too deep MIME structure"),ok["_mime_errors"])
        self.assertEqual("text/plain",leaves(ok)[0]["ctyp"])
        for n in (MAX_MIME_DEPTH+1,1500):  # nem lehet RecursionError
            with self.subTest(depth=n): self.assertIn((3,"too deep MIME structure"),self.parse(nested(n))["_mime_errors"])

    def test_empty_and_truncated_input(self):
        for msg in (b"",b"\n",b"\r\n",b"x",b"Subject: x",b"Content-Type: multipart/mixed; boundary=",b"Content-Type",b":\n\n",b"\0"*50):
            with self.subTest(msg=msg): self.parse(msg)
        msg=mixed().encode()
        for i in range(len(msg)): self.parse(msg[:i])

    def test_lazy_decoding_gives_the_same(self):
        msg=mixed().encode()
        for a,b in zip(leaves(parse_eml(msg,decode=True)),leaves(parse_eml(msg,decode="lazy"))):
            self.assertNotIn("payload",b)
            self.assertEqual(a["payload"],get_payload(b))

class TestBrokenStructure(MimeTestCase):
    # a csatolmanynak minden hibas valtozatban elo kell kerulnie, kulonben a virusszuro nem latja
    def check_found(self,msg,*errors):
        for eml in self.both_newlines(msg): self.assertIn(DATA,[l["payload"] for l in leaves(eml)])
        self.check_errors(msg,*errors)

    def test_missing_boundary_parameter(self):
        self.check_found(mixed(""),(3,"multipart without boundary parameter"))

    def test_wrong_boundary_parameter(self):
        for params in ('; boundary="OTHER"','; boundary="bnd"'):
            with self.subTest(params=params): self.check_found(mixed(params),(3,"wrong boundary in the header"))

    def test_boundary_with_a_suffix_in_the_body(self):
        self.check_found(mixed().replace("--BND\n","--BND_x\n").replace("--BND--","--BND_x--"),(3,"wrong boundary in the header"))

    def test_wrong_boundary_of_an_inner_multipart(self):
        self.check_found(TOP+'Content-Type: multipart/mixed; boundary="K"\n\n--K\nContent-Type: multipart/mixed; boundary="OTHER"\n\n'
            +TEXT+attachment()+"--K--\n",(3,"wrong boundary in the header"))

    def test_no_content_type(self):
        self.check_found(TOP+"\n"+TEXT+attachment(),(3,"no content-type, but found a boundary"))

    def test_no_boundary_line_at_all(self):
        part=attachment().split("\n",1)[1].replace("--BND--\n","")
        self.check_found(TOP+"Content-Type: multipart/mixed"+BND+"\n\nhello\n\n"+part,(3,"boundary not found"),(3,"header before the first boundary"))

    def test_no_closing_boundary(self):
        self.check_found(mixed().replace("--BND--\n",""),(1,"no closing boundary"))

    def test_missing_semicolon_before_the_boundary(self):
        self.check_found(mixed(' boundary="BND"'))

    def test_header_split_by_an_empty_line(self):
        self.check_found(mixed().replace("MIME-Version","\nMIME-Version"),(1,"header is split by an empty line"))

    def test_no_empty_line_after_the_part_header(self):
        msg=mixed().replace("text/plain\n\nhello","text/plain\nhello")
        self.check_found(msg,(1,"no empty line after the part header"))
        for eml in self.both_newlines(msg): self.assertEqual(b"hello",eml["parts"][0]["payload"].strip())

    def test_part_without_header(self):
        msg=mixed().replace("Content-Type: text/plain\n\nhello","hello")
        self.check_found(msg,(1,"MIME part without header"))
        for eml in self.both_newlines(msg): self.assertEqual(([],b"hello"),(eml["parts"][0]["headers"],eml["parts"][0]["payload"].strip()))

    def test_quoted_mail_in_the_text_is_not_a_part(self):
        for intro,raw in (("Returned mail:\n\n",mixed()),("","".join("> "+l for l in mixed().splitlines(True)))):
            msg=TOP+"Content-Type: text/plain\n\n"+intro+raw
            for eml in self.both_newlines(msg): self.assertEqual([],eml["parts"])
            self.check_errors(msg)
        eml=self.parse(TOP+"\nReturned mail:\n\n"+mixed())  # Content-Type nelkul sem
        self.assertEqual([],eml["parts"])

class TestTransferEncoding(MimeTestCase):
    def body(self,cte,body,ctype="application/octet-stream"):
        eml=self.parse("Content-Type: %s\nContent-Transfer-Encoding: %s\n\n%s"%(ctype,cte,body))
        return eml["payload"],eml["_mime_errors"]

    def test_several_or_misspelled_headers(self):
        redefined=(2,"content-transfer-encoding redefined")
        for cte,errors in (("Content-Transfer-Encoding: base-64\n",[(2,"unknown transfer-encoding: b'base-64'")]),
                           ("Content-Transfer-Encoding: BASE64\n",[]),
                           (CTE+"Content-Transfer-Encoding: 7bit\n",[redefined]),
                           ("Content-Transfer-Encoding: 7bit\n"+CTE,[redefined])):
            with self.subTest(cte=cte):
                eml=self.parse(mixed(cte=cte))
                self.assertEqual(DATA,eml["parts"][1]["payload"])
                self.assertEqual(errors,eml["_mime_errors"])

    def test_base64(self):
        after=(3,"base64: data after the padding")
        for data,expected,errors in (("aGVsbG8=",b"hello",[]),("aGVsbG8",b"hello",[]),("aGVs\n bG8=\n",b"hello",[]),
                                     ("aGVsbG8=gd29ybGQ=",b"hello world",[after]),
                                     ("aGVsbG8gd29ybGQhA",b"hello world!",[(2,"base64: extra character at the end")])):
            with self.subTest(data=data): self.assertEqual((expected,errors),self.body("base64",data))

    def test_base64_with_foreign_characters_or_padding_inside(self):
        # mint az Outlook: az idegen karaktereket es a '=' jeleket kihagyja, a tobbit egyben dekodolja
        after=[(3,"base64: data after the padding")]
        b64=B64.replace("\n","").rstrip("=")
        for name,data,extra,errors in (
                ("dot first","."+B64,"",[]),("foreign inside",B64[:40]+"(*)"+B64[40:],"",[]),
                ("= first","="+B64,"",after),("==== first","====\n"+B64,"",after),
                ("= after 2 letters",B64[:42]+"="+B64[42:],"",after),("= after 3 letters",B64[:43]+"="+B64[43:],"",after),
                ("AA== first","AA==\n"+B64,"AA",after),("AAA= first","AAA=\n"+B64,"AAA",after)):  # ezek betui is szamitanak
            with self.subTest(name=name):
                eml=self.parse(mixed().replace(B64,data))
                joined=extra+b64
                joined=joined[:len(joined)-(len(joined)%4==1)]
                self.assertEqual(base64.b64decode(joined+"="*(-len(joined)%4)),eml["parts"][1]["payload"])
                if not extra: self.assertEqual(DATA,eml["parts"][1]["payload"])
                self.assertEqual(errors,eml["_mime_errors"][:1])

    def test_base64_in_two_padded_pieces(self):
        a,b=(base64.b64encode(x).decode() for x in (DATA[:100],DATA[100:]))
        self.assertTrue(a.endswith("=="))
        eml=self.parse(mixed().replace(B64,a+"\n"+b+"\n"))
        self.assertEqual(base64.b64decode(a.rstrip("=")+b.rstrip("=")+"==="),eml["parts"][1]["payload"])
        self.assertIn((3,"base64: data after the padding"),eml["_mime_errors"])

    def test_quoted_printable(self):
        invalid=(2,"quoted-printable: invalid code")
        for data,expected,errors in (("a=3Db =C3=A9=\nx",b"a=b \xc3\xa9x",[]),("a=zz",b"a=zz",[invalid]),
                                     ("é",b"\xc3\xa9",[(1,"quoted-printable: 8 bit character")])):
            with self.subTest(data=data): self.assertEqual((expected,errors),self.body("quoted-printable",data,"text/plain"))
        self.assertEqual((b"\x01\x02",[]),self.body("quoted-printable","=01=02"))                  # binaris adatban nem hiba
        self.assertEqual([invalid],self.body("quoted-printable","=01=02","text/plain")[1])

    def test_unknown_encoding_leaves_the_data(self):
        self.assertEqual((b"a=3Db",[(2,"unknown transfer-encoding: b'x-foo'")]),self.body("x-foo","a=3Db"))

    def test_plain_text_marked_as_base64(self):
        self.assertEqual((b"<b>plain text</b>",[(2,"plain text marked as base64")]),self.body("base64","<b>plain text</b>","text/html"))

    def test_attachment_cannot_be_hidden_as_text(self):
        # a base64 ele tett idegen karaktertol a csatolmany nem lehet "sima szoveg": a levelezok igy is dekodoljak
        for ctype in ("text/plain","text/html"):
            for prefix in (".","<!-- -->"):
                with self.subTest(ctype=ctype,prefix=prefix):
                    msg=mixed(ctype=ctype).replace("\n\nUEs","\n\n"+prefix+"UEs")
                    self.assertIn("\n\n"+prefix,msg)
                    att=self.parse(msg)["parts"][1]
                    self.assertEqual("base64",att["encoding"])
                    if prefix==".": self.assertEqual(DATA,att["payload"])

    def test_name_or_disposition_is_enough_for_an_attachment(self):
        for head in ('Content-Type: text/plain; name="a.zip"\n',"Content-Type: text/plain; name*=UTF-8''a.zip\n",
                     'Content-Type: text/plain\nContent-Disposition: inline; filename="a.zip"\n',"Content-Type: text/plain\nContent-Disposition: attachment\n"):
            with self.subTest(head=head): self.assertEqual(DATA,self.parse(head+CTE+"\n."+B64)["payload"])

    def test_undeclared_qp_is_only_an_error_of_the_text(self):
        qp="a =3D b =3D c =3D d, =C3=A1rv=C3=ADz=\nt"
        self.check_errors("Content-Type: text/plain\n\n"+qp,(1,"quoted-printable text without declaration"))
        self.check_errors('Content-Type: text/plain; name="a.txt"\n\n'+qp)

    def test_qp_detection(self):
        for data,expected in ((b"a =3D b =3D c =3D d",True),(b"=C3=A1rv=C3=ADzt=C5=B1r=C5=91",True),
                              (b"soft line=\nbreaks in=\nthe text",True),
                              (b"a = b, c = d, e = f",False),(b"width=device-width =\"x\"",False),
                              (b"http://a.example/?x=3Dab&y=3Dcd&z=3Def",False),(b"no equal sign",False)):
            with self.subTest(data=data): self.assertEqual(expected,qp_detect(data))
        self.assertFalse(qp_detect(b"a =3D b =3D c =3D d","text/calendar"))

    def test_undeclared_base64(self):
        text=b"hello world, hello world! "*8
        enc=base64.encodebytes(text)
        self.assertEqual(text,undo_transfer(enc))
        self.assertEqual(text,undo_transfer(base64.encodebytes(enc)))       # ketszeresen kodolt
        for data in (b"0123456789abcdef"*4,                                  # hash
                     b"See the certificate:\n"+enc):                         # szoveg is van mellette
            with self.subTest(data=data[:20]): self.assertEqual(data,undo_transfer(data))

class TestHeaders(MimeTestCase):
    def test_folded_and_malformed_headers(self):
        for eml in self.both_newlines("Subject: folded\n\tline\nbad header line\nContent-Type: text/html;\n charset=UTF-8\n\nx"):
            self.assertEqual(b"Subject: folded line",eml["headers"][0])
            self.assertEqual(("text/html","utf-8",b"x"),(eml["ctyp"],eml["charset"],eml["payload"]))
        for bad in (" Subject: x","\tSubject: x","Content-Type","Content-Disposition","Content-Transfer-Encoding"):
            with self.subTest(bad=bad): self.assertEqual(b"body",self.parse(bad+"\nContent-Type: text/plain\n\nbody")["payload"])

    def test_defaults(self):
        eml=self.parse("Subject: x\n\nbody")
        self.assertEqual(("text/plain",None,"",None,None),tuple(eml[k] for k in ("ctyp","charset","encoding","disp","name")))

    def test_redefined_headers(self):
        self.check_errors("Content-Type: text/plain\nContent-Type: text/plain\n\nx",(1,"content-type redefined"))
        self.check_errors("Content-Type: text/plain\nContent-Disposition: inline\nContent-Disposition: inline\n\nx",(1,"content-disposition redefined"))

    def test_too_long_header(self):
        self.check_errors("X-Long: "+"x"*9000+"\n\nx",(1,"header line too long"))
        self.check_errors("To: "+"a@example.com, "*900+"\nCc: "+"a@example.com, "*900+"\n\nx")  # sok cimzett lehet

    def test_same_error_counts_once(self):
        part="--BND\nContent-Type: text/plain\nContent-Type: text/plain\n\nx y z\n"
        self.check_errors(TOP+"Content-Type: multipart/mixed"+BND+"\n\n"+part*5+"--BND--\n",(1,"content-type redefined"))

    def test_parameters(self):
        for header,expected in (
                (b' text/plain; charset=utf-8',{b"_":b"text/plain",b"charset":b"utf-8"}),
                (b' "text/html" ; CharSet \t = "utf-8" ;',{b"_":b"text/html",b"charset":b"utf-8"}),
                (b' multipart/mixed boundary="x;y"',{b"_":b"multipart/mixed",b"boundary":b"x;y"}),
                (br' a/b; name="a\"b\\c.txt"',{b"_":b"a/b",b"name":br'a"b\c.txt'}),
                (b" a/b; name='a b.txt'; x=O'Brien",{b"_":b"a/b",b"name":b"a b.txt",b"x":b"O'Brien"}),
                (b"",{b"_":b""})):
            with self.subTest(header=header): self.assertEqual(expected,parse_ctyp(header))

    def test_file_names(self):
        for params,expected in (
                ('filename="a.zip"',"a.zip"),("filename=a b.zip","a b.zip"),
                ('filename="=?UTF-8?B?c3rDoW1sYS5wZGY=?="',"számla.pdf"),
                ('filename="=?iso-8859-2?Q?sz=E1mla.pdf?="',"számla.pdf"),
                ('filename="számla.pdf"',"számla.pdf"),
                ("filename*=UTF-8''sz%C3%A1mla.pdf","számla.pdf"),
                ("filename*=iso-8859-2'hu'sz%E1mla.pdf","számla.pdf"),
                ("filename*0*=UTF-8''hossz%C3%BA; filename*2=\".pdf\"; filename*1*=_n%C3%A9v","hosszú_név.pdf"),
                ('filename*0="a"; filename*1=".exe"',"a.exe"),
                ("filename=\"wrong.txt\"; filename*=UTF-8''right.exe","right.exe")):
            with self.subTest(params=params):
                self.assertEqual(expected,self.parse("Content-Type: application/x\nContent-Disposition: attachment; %s\n\nx"%params)["name"])

    def test_name_of_the_content_type(self):
        self.assertEqual("a.exe",self.parse('Content-Type: application/x; name="a.exe"\n\nx')["name"])
        self.assertEqual("b.exe",self.parse('Content-Type: application/x; name="a.exe"\nContent-Disposition: attachment; filename="b.exe"\n\nx')["name"])
        self.assertIsNone(ct_param({},b"name"))

if __name__=="__main__":
    unittest.main()
