# Az eml2str.py beepitett RTF kinyerojenek (rtf_fallback_text) tesztjei. Futtatas a repo gyokerebol: python3 -m unittest discover tests
import os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),".."))
from eml2str import rtf_fallback_text,rtf_font_codepages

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

if __name__=="__main__":
    unittest.main()
