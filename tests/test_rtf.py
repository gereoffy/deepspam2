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

if __name__=="__main__":
    unittest.main()
