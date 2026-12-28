# Az eml2str.py beepitett RTF kinyerojenek (rtf_fallback_text) tesztjei. Futtatas a repo gyokerebol: python3 -m unittest discover tests
import os,sys,unittest
from unittest.mock import patch
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),".."))
import eml2str as E
from eml2str import rtf_fallback_text,rtf_font_codepages,parse_rtfhead

class TestRtfFallback(unittest.TestCase):
    def check(self,rtf,expected):
        self.assertEqual(expected,rtf_fallback_text(rtf))

    def test_footnote_is_kept(self):
        self.check(r"{\rtf1 a{\footnote note}b}","anoteb")
        self.check(r"{\rtf1 a{\*\footnote note}b}","anoteb")
        self.check(r"{\rtf1 a{\pict{\*\footnote note}}b}","ab")  # a szulo csoport rejtett

    def test_skipped_group_name_is_not_the_first_word(self):
        self.check(r"{\rtf1 a{\object\objw1\objh2{\+\objupdate\*\objdata 0105}}b}","ab")
        self.check(r"{\rtf1 a\object1\objw1{\+\objupdate1\*\objdata2 0105{\*\x 1}02}}","a")
        self.check(r"{\rtf1 a{*\generator Writer;}b}","a*b")  # hibas: a \ hianyzik a * elol

    def test_whitespace_before_the_group_name(self):
        self.check("{\\rtf1 a{\n\\*\\unknown x}b{\r\n\\colortbl;\\red0;}c}","abc")
        self.check("{\\rtf1 a{ \\pict 0102}b}","a b")

    def test_font_table_after_whitespace(self):
        rtf="{\\rtf1\\ansi{ \\fonttbl {\\f0\\fcharset238 Times;}}\\f0\\'f5}"
        self.assertEqual({"0":"cp1250"},rtf_font_codepages(rtf))
        self.check(rtf," \u0151")

    def test_star_inside_a_group_does_not_hide(self):
        self.check(r"{\rtf1 a{\b\*\cs121 text}b}","atextb")

    def test_lsdlockedexcept_without_latentstyles(self):
        self.check(r"{\rtf1{\lsdlockedexcept \lsdqformat2 Normal;\lsdpriority9 heading 1;}text}","text")
        self.check(r"{\rtf1{\*\latentstyles{\lsdlockedexcept Normal;}}text}","text")

    def test_mac_charsets(self):
        for n,expected in ((77,"\u2026"),(84,"\u2026"),(83,"\u2026"),(89,"\u2026"),(78,"\uff89"),(200,"\u00c9")):  # 200: nincs ilyen, marad a cp1252
            with self.subTest(fcharset=n):
                self.check(r"{\rtf1\ansi{\fonttbl{\f0\fcharset%d X;}}\f0\'c9}"%n,expected)

    def test_huge_numbers(self):
        for digits in (10,11,5000):  # az int() 4300 szamjegy felett kivetelt dob (python 3.11+)
            with self.subTest(digits=digits):
                n="9"*digits
                self.check(r"{\rtf1\ansi{\fonttbl{\f0\fcharset%s X;}}\f0 caf\'e9}"%n,"café")
                for word in ("bin","uc","u","f","deff","ansicpg"): rtf_fallback_text(r"{\rtf1 a{\pict\%s%s x}\%s%s b}"%(word,n,word,n))

    def test_text_and_special_characters(self):
        self.check(r"{\rtf1 a\par b\line c\tab d\~e\_f\-g\{\}\\}","a\nb\nc\td\xa0e-fg{}"+chr(92))
        self.check("{\\rtf1 a\r\nb\nc}","abc")  # a sorveg nem szamit
        self.check(r"{\rtf1 text} after the document","text")

    def test_unicode_characters_and_their_replacement(self):
        for rtf,expected in ((r"\uc1#945?x","αx"),(r"#945?x","αx"),(r"\uc0#945 x","αx"),(r"\uc2#945 abx","αx"),(r"\uc1#945\'e1x","αx"),
                             (r"\uc1#945\tab x","αx"),(r"\uc2#945 a{\b x}y","αxy"),(r"\uc2#945 a{x}y","αxy"),(r"{\uc2#945 ab}#946?x","αβx"),
                             (r"\uc1#-3913?x",chr(0xf0b7)+"x"),(r"\uc1#945\bin3 {}\x","αx")):
            with self.subTest(rtf=rtf): self.check(r"{\rtf1 "+rtf.replace("#",chr(92)+"u")+"}",expected)
        smile=r"{\rtf1 #-10179?#-8704?}".replace("#",chr(92)+"u")
        self.assertEqual("😀",E.fix_surrogates(rtf_fallback_text(smile)))
        self.assertEqual("�",E.fix_surrogates(rtf_fallback_text(smile[:-9]+"}")))  # a parja nelkul

    def test_binary_data_may_contain_braces(self):
        self.check(r"{\rtf1 a{\pict\bin4 }}{\x}b}","ab")

    def test_hidden_groups(self):
        for group in (r"{\stylesheet{\s0 Normal;}}",r"{\info{\author John}}",r"{\*\generator Writer;}",r"{\header page 1}",r"{\pict 0102}"):
            with self.subTest(group=group): self.check(r"{\rtf1 a"+group+"b}","ab")

    def test_text_box_and_link(self):
        self.check(r"{\rtf1 a{\shp{\*\shpinst{\sp{\sn x}{\sv 1}}{\shptxt box}}{\shprslt box}}b}","aboxb")
        self.check(r"{\rtf1 {\field{\*\fldinst HYPERLINK http://a.example}{\fldrslt link}}}","link")

    def test_font_charsets(self):
        self.check(r"{\rtf1\ansi{\fonttbl{\f0\fcharset0 A;}{\f1\fcharset238 B;}{\f2\fcharset204 C;}}\f0\'e3{\f1\'e3}\f2\'e3\f0\'e3}","ãăгã")
        self.check(r"{\rtf1\ansi{\fonttbl{\f0\fcharset128 A;}}\f0\'93\'fa\'96\'7b}","日本")   # tobb bajtos karakterek
        self.check(r"{\rtf1\deff1{\fonttbl{\f0\fcharset204 A;}{\f1\fcharset238 B;}}\f0\'e3\plain\'e3}","гă")

    def test_broken_documents_do_not_raise(self):
        rtf=r"{\rtf1\ansi{\fonttbl{\f0\fcharset238 A;}}a{\pict\bin2 }}}\'e9 \uc1{\*\x y}{\b z}}"
        for i in range(len(rtf)+1): rtf_fallback_text(rtf[:i])
        for s in ("}"*50,"{"*50,"{\\rtf1 a}}}b","\\"): rtf_fallback_text(s)

class TestRtfMail(unittest.TestCase):
    def test_codepage(self):
        self.assertEqual("cp1250",parse_rtfhead(br"{\rtf1\ansi\ansicpg1250 x}","utf-8"))

    def test_rtf_part(self):
        rtf=br"{\rtf1\ansi\ansicpg1250 \'e1rv\'edzt\'fbr\'f5}"
        with patch.object(E,"rtf_support",False):  # a beepitett kinyerovel, akkor is, ha van striprtf
            for ctyp in (b"text/rtf",b"application/rtf"):
                with self.subTest(ctyp=ctyp): self.assertEqual("árvíztűrő",E.eml2str(b"Content-Type: "+ctyp+b"; charset=windows-1252\n\n"+rtf))

if __name__=="__main__":
    unittest.main()
