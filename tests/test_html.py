# Az eml2str.py HTML -> szoveg atalakitasanak (html2text) tesztjei: sortoresek, szohatarok, a tagek vege, a kihagyott blokkok, a rejtett
# szoveg es a level eleji preheader, az URL-lista; es a HTML resz kodlapja / entitasai (parse_htmlhead, decode_payload).
# Az elvart szoveg a bongeszo megjeleniteset (innerText) koveti. Futtatas a repo gyokerebol: python3 -m unittest discover tests
import os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),".."))
from eml2str import html2text,tag_type,parse_htmlhead,decode_payload

class HtmlTestCase(unittest.TestCase):
    def text(self,html):
        data=html.encode("utf-8")
        out=html2text(data)
        self.assertEqual(out,html2text(data,True)[0])  # debug modban a tag veget nem a regex, hanem a byte-onkenti kereso adja: egyezniuk kell
        return out.decode("utf-8")
    def check(self,*cases):  # (html, elvart szoveg) parok
        for html,expected in cases:
            with self.subTest(html=html): self.assertEqual(expected,self.text(html))

class TestLineBreaks(HtmlTestCase):
    def test_br(self):
        self.check(("a<br>b","a\nb"),("a<br/>b","a\nb"),("a<BR />b","a\nb"),("a</br>b","a\nb"),      # a </br> is <br>
                   ("a<br><br>b","a\n\nb"),("a<br> <br>b","a\n\nb"),("<p>a<br>b</p>","a\nb"))

    def test_blocks(self):
        self.check(("<div>a</div><div>b</div>","a\nb"),
                   ("<div>a</div> <div>b</div>","a\nb"),
                   ("a<div><div><div>b</div></div></div>c","a\nb\nc"),                              # az egymas melletti blokkhatarok nem adodnak ossze
                   ("<h1>Title</h1>text","Title\ntext"),
                   ("<ul><li>a</li><li>b</li></ul>","a\nb"),
                   ("<blockquote>a</blockquote>b","a\nb"),
                   ("a<hr>b","a\nb"),
                   ("<table><tr><td>a</td><td>b</td></tr><tr><td>c</td></tr></table>","a b\nc"),    # sor: sortores, cella: szokoz
                   ("<table><caption>a</caption><tr><td>b</table>","a\nb"),
                   ("<p>a<table><caption>b</caption><tr><td>c</table>","a\n\nb\nc"),
                   ("a<select><option>b<option>c</select>d","a\nb\nc\nd"),
                   ("<DIV>a</DIV><P>b</P>c","a\n\nb\n\nc"))

    def test_paragraphs(self):
        self.check(("<p>a</p><p>b</p>","a\n\nb"),                                                    # bekezdeshatar: ures sor
                   ("<p>a</p> <p>b</p>","a\n\nb"),
                   ("<p>a</p>b","a\n\nb"),
                   ("<p>a<p>b","a\n\nb"),                                                            # a zaro tag elhagyhato
                   ("a<p></p>b","a\n\nb"),                                                           # az ures bekezdes nem ad plusz sort
                   ("<p>a<br></p><p>b</p>","a\n\n\nb"))                                              # a <br> viszont hozzaadodik

    def test_block_closes_the_open_paragraph(self):
        self.check(("<p>a<div>b</div>c","a\n\nb\nc"),
                   ("<p>a<table><tr><td>b</td></tr></table>c","a\n\nb\nc"),
                   ("<p>a<span>b</span><ul><li>c</ul>d","ab\n\nc\nd"))

    def test_no_break_at_the_ends(self):
        self.check(("<div><br>a<br></div>","a"),("<html><head></head><body><p>a</p></body></html>","a"),("<b>",""))

    def test_whitespace_is_collapsed(self):
        self.check(("<b>a</b> \n\t b","a b"),("<b>a</b> <i>b</i>","a b"),("<div> a </div>\n<div>\n b\n</div>","a\nb"))

    def test_pre(self):  # a whitespace-megorzo elemekben a sorveg sortores (DSN levelek <pre>-be irt fejlecei)
        self.check(("<pre>a\nb</pre>","a\nb"),("<PRE>a\nb</PRE>","a\nb"),("<pre>a\r\nb</pre>","a\nb"),("<pre>a\n\nb</pre>","a\n\nb"),
                   ("<pre>\na\nb\n</pre>","a\nb"),("<pre>\r\na\r\nb</pre>","a\nb"),                 # a nyito tag utani elso sorveg nem szamit
                   ("<pre>a<b>x\ny</b>z\nw</pre>","ax\nyz\nw"),                                     # a belso tagek utan is
                   ("<pre>a\nb</pre>c\nd","a\nb\nc d"),                                              # a zaro tag utan mar nem
                   ("<pre>a</pre><pre>b</pre>","a\nb"),
                   ("<textarea>a\nb</textarea>","a\nb"),("<xmp>a\nb</xmp>","a\nb"),("<listing>a\nb</listing>","a\nb"),
                   ("<b>a</b><pre>\r\n\r\nb</pre>","a\n\nb"),("a<br><pre>\n\nb</pre>","a\n\n\nb"),       # csak az elso sorveg marad ki
                   ("<pre>a<b>\nb</b></pre>","a\nb"))                                                 # belso tag utan az elso is szamit

class TestWords(HtmlTestCase):
    # a szo kozepebe irt tag: a szuronek azt kell latnia, amit az olvaso lat
    def test_inline_tags_do_not_split_the_word(self):
        self.check(("vi<b>ag</b>ra","viagra"),("vi<span>ag</span>ra","viagra"),("vi<font color=red>ag</font>ra","viagra"),
                   ("acco<wbr>unt","account"),("acco<img src=x.gif>unt","account"),("x<sup>2</sup>","x2"),("a<label>b</label>c","abc"))

    def test_comments_do_not_split_the_word(self):
        self.check(("vi<!-- x -->agra","viagra"),("vi<!x>agra","viagra"),("vi<?xml x?>agra","viagra"),
                   ("vi</ x>agra","viagra"),("vi</>agra","viagra"))                                  # </ + nem betu: ez is komment

    def test_never_shown_tags_do_not_split_the_word(self):
        self.check(("vi<style>p{}</style>agra","viagra"),("vi<script>x</script>agra","viagra"),("vi<title>T</title>agra","viagra"),
                   ("vi<meta name=x>agra","viagra"),("vi<link rel=x>agra","viagra"))

    def test_unknown_tags_do_not_split_the_word(self):
        self.check(("vi<x></x>agra","viagra"),("vi<x>ag</x>ra","viagra"),("Buda<o:p></o:p>pest","Budapest"),("a<st1:city>b</st1:city>c","abc"))

    def test_tag_name_does_not_end_after_the_letters(self):  # <br<br>, <p-p>, <h7>: nem br, p vagy h, hanem ismeretlen tag
        self.check(("a<br<br>b","ab"),("a<p-p>b","ab"),("a<p1>b","ab"),("a<a1>b</a1>c","abc"),("a<h7>b</h7>c","abc"),
                   ('a<style="x">visible</style>b',"avisibleb"),                                     # nem style blokk: a tartalma latszik
                   ("a<h1 >b","a\nb"),("a<h2/>b","a\nb"))

    def test_cells_and_form_controls_are_spaces(self):
        self.check(("<td>a</td><td>b</td>","a b"),("a<th>b","a b"),("a<input>b","a b"),("a<button>b</button>c","a b c"),("a<rt>b</rt>c","a b c"))

class TestTagEnd(HtmlTestCase):
    def test_text_without_tags_is_not_html(self):
        for text in ("plain text","a < b and c > d","a<b","x <","<","a \n\t b"):
            with self.subTest(text=text): self.assertEqual(text,self.text(text))

    def test_less_than_sign_in_the_text(self):  # tag csak betuvel, / ! ? jellel kezdodhet
        self.check(("1 < 2 <b>x</b>","1 < 2 x"),("a <3 b <i>c</i>","a <3 b c"),("a<1>b<i>c</i>","a<1>bc"),("<i>a</i> < b","a < b"))

    def test_quoted_value_may_contain_the_closing_sign(self):
        self.check(('<a title="a>b">x</a>',"x"),("<a title='a>b'>x</a>","x"),('<a title = "a>b" >x',"x"),("<a title= 'a>b'>x","x"),
                   ('<a title="a\'>b">x',"x"),('<a/title="a>b">x',"x"),('<p\nclass="a>b"\n>x',"x"))

    def test_quote_opens_a_value_only_after_the_equal_sign(self):  # mint a bongeszokben: a tag nem tarthat tovabb, mint ott
        self.check(('<id="x>y',"y"),                    # a tag neveben
                   ('<a "x>y">z','y">z'),               # attributum neve helyen
                   ('<a title="a"b>c">d','c">d'),       # a lezart ertek utan
                   ("<a b=c>d>e","d>e"),                # idezojel nelkuli ertek: az elso > zarja
                   ('<a x=y=">">z','">z'),
                   ('<a b /="x>y">z','y">z'),           # a / utan uj attributum kezdodik, a neve lehet = is
                   ('<i>a</i></ b="x>y">z','ay">z'))       # </ + nem betu: komment, az elso > zarja

    def test_unclosed_tag_lasts_to_the_end(self):
        self.check(('<p>a</p><a title="x>y',"a"),("<p>a</p><b class=x","a"),("a<!-- b","a"),
                   ("a<!-- b <i>c</i>d","acd"))         # lezaratlan komment: az elso >-ig tart, az utana allo szoveg nem veszhet el

    def test_comment_doctype_and_xml(self):
        self.check(("a<!-- b > c -->d","ad"),("a<!-- <p>b</p> -->d","ad"),("<!DOCTYPE html><p>a","a"),('<?xml version="1.0"?><p>a',"a"),
                   ('<!DOCTYPE html PUBLIC "-//W3C//DTD HTML 4.01//EN"><p>a',"a"))

class TestSkippedBlocks(HtmlTestCase):
    def test_content_is_skipped(self):
        self.check(("<style>p{color:red}</style>text","text"),("<title>Title</title>text","text"),("<svg><text>x</text></svg>text","text"),
                   ("<math><annotation>x</annotation></math>text","text"),
                   ("<script>if(a<b){}</script>text","text"),                                        # a blokkban a < nem tag
                   ("<script>document.write('<p>x</p>')</script>text","text"),
                   ('<style type="text/css">\n<!-- p{} -->\n</style>text',"text"))

    def test_end_tag(self):
        self.check(("<style>a</STYLE>text","text"),("<STYLE>a</style>text","text"),
                   ("<style>a</b>c</style>text","text"),                                             # mas zaro tag nem zarja le
                   ("a<style>b","a"))                                                                # zaro tag nelkul a vegeig tart

    def test_cdata(self):
        self.check(("<script><![CDATA[ </script> ]]></script>text","text"),("<style><![CDATA[ p{} ]]></style>text","text"))

class TestTagType(unittest.TestCase):
    def test_type_and_name(self):  # 1: nyito, -1: zaro, 0: onmagaban allo
        for tag,expected in ((b"div",(1,"div")),(b"div class=x",(1,"div")),(b"\np",(1,"p")),(b"/div",(-1,"div")),(b" / p",(-1,"p")),
                             (b"br",(0,"br")),(b"br/",(0,"br")),(b"/br",(0,"br")),(b"img src=x",(0,"img")),(b"p/",(0,"p")),
                             (b"!doctype html",(0,"!")),(b"!-- x --",(0,"!")),(b"?xml",(0,"?"))):
            with self.subTest(tag=tag): self.assertEqual(expected,tag_type(tag))

    def test_headings(self):  # h1..h6 neve h
        for tag,expected in ((b"h1",(1,"h")),(b"h6 id=x",(1,"h")),(b"/h2",(-1,"h")),(b"h1/",(0,"h")),(b"h7",(1,"h7")),(b"h12",(1,"h12"))):
            with self.subTest(tag=tag): self.assertEqual(expected,tag_type(tag))

    def test_name_with_other_characters(self):  # a teljes nevet adja, nem csak a betuket
        for tag,expected in ((b"o:p",(1,"o:p")),(b"/o:p",(-1,"o:p")),(b"a1",(1,"a1")),(b"p-p",(1,"p-p")),(b"br<br",(1,"br<br")),
                             (b'style="x"',(1,'style="x"'))):
            with self.subTest(tag=tag): self.assertEqual(expected,tag_type(tag))

class TestHidden(HtmlTestCase):
    VISIBLE,HIDDEN="ahidden textb","ab"
    def styled(self,style,tag="span"):  # lathato szoveg utan all, igy nem preheader
        return self.text('<b>a</b><%s style="%s">hidden text</%s>b'%(tag,style,tag))
    def check_styles(self,expected,*styles):
        for style in styles:
            with self.subTest(style=style): self.assertEqual(expected,self.styled(style))

    def test_display_none(self):
        self.check_styles(self.HIDDEN,"display:none","display: none","display : none","DISPLAY:NONE","display:\tnone","dis\nplay:none",
                          "color:red;display:none;","display:none !important")
        self.check_styles(self.VISIBLE,"display:inline","display:block","color:red")
        self.check(("<b>a</b><span style='display:none'>hidden text</span>b","ab"),("<b>a</b><span style=display:none>hidden text</span>b","ab"))

    def test_visibility(self):
        self.check_styles(self.HIDDEN,"visibility:hidden","visibility: hidden;")
        self.check_styles(self.VISIBLE,"visibility:visible","backface-visibility:hidden")

    def test_font_size(self):  # legfeljebb 2 px, az utolso ertek szamit
        self.check_styles(self.HIDDEN,"font-size:0","FONT-SIZE: 0","font-size:0px","font-size:1px","font-size:2px","font-size:1pt","font-size:1.5pt",
                          "font-size:0.1em","font-size:.1em","font-size:0.1rem","font-size:0.1pc","font-size:10%","font-size:14px;font-size:1px")
        self.check_styles(self.VISIBLE,"font-size:3px","font-size:2pt","font-size:1em","font-size:100%","font-size:small","font-size:1vw",
                          "font-size:12","font-size:1",           # egyseg nelkul ervenytelen: a bongeszo nem veszi figyelembe
                          "font-size:1px;font-size:14px")

    def test_max_height(self):
        self.check_styles(self.HIDDEN,"max-height:0","max-height:0px","max-height:0.0px","max-height:0!important","max-height: 0 ;overflow:hidden",
                          "max-height:10px;max-height:0")
        self.check_styles(self.VISIBLE,"max-height:10px","max-height:0.5em","max-height:0%","max-height:0;max-height:10px")

    def test_opacity(self):  # 0.5 alatt
        self.check_styles(self.HIDDEN,"opacity:0","opacity:0.4","opacity:.4","opacity:40%","opacity:1;opacity:0")
        self.check_styles(self.VISIBLE,"opacity:0.5","opacity:0.9","opacity:50%","opacity:1","opacity:0;opacity:1")

    def test_mso_hide(self):
        self.check_styles(self.HIDDEN,"mso-hide:all","mso-hide: all")

    def test_whole_content_of_the_hidden_element(self):  # a benne levo tagekkel egyutt
        for style in ("display:none","visibility:hidden"):
            with self.subTest(style=style):
                self.assertEqual("AB",self.text('<b>A</b><span style="%s">hidden <i>hidden</i> hidden <span>hidden</span> hidden</span>B'%style))
        self.check(('<b>A</b><div style="display:none"><p>hidden</p><b>hidden</b></div>shown',"Ashown"),
                   ('<b>A</b><div style="display:none">hidden<div>hidden</div>hidden</div>shown',"Ashown"),           # ugyanolyan tag belul
                   ('<b>A</b><div style="display:none">hidden<p>hidden<p>hidden</div>shown',"Ashown"),
                   ('<b>A</b><div style="display:none"><table><tr><td>hidden<td>hidden</table>hidden</div>shown',"Ashown"),
                   ('<b>A</b><div style="display:none"><ul><li>hidden<li>hidden</ul>hidden</div>shown',"Ashown"),
                   ('<b>A</b><div style="display:none">hidden<div style="display:block">hidden</div>hidden</div>shown',"Ashown"),
                   ('<b>A</b><div style="display:none">hidden</b>hidden</p>hidden</div>shown',"Ashown"),              # kobor zaro tag nem zarja le
                   ('<b>A</b><div style="display:none">hidden<p>hidden',"A"))                                         # lezaratlan: a vegeig tart

    def test_hidden_element_closed_by_the_next_one(self):  # p, li, td, tr: a zaro tagjuk elhagyhato
        self.check(('<b>A</b><p style="display:none">hidden<p>shown',"A\n\nshown"),
                   ('<ul><li>A<li style="display:none">hidden<li>shown</ul>',"A\nshown"),
                   ('<table><tr><td>A</td><td style="display:none">hidden<td>shown</table>',"A shown"),
                   ('<table><tr><td>A</td></tr><tr style="display:none"><td>hidden<tr><td>shown</table>',"A\nshown"),
                   ('<table><tr><th>A<th style="display:none">hidden<th>shown</table>',"A shown"))

    def test_nested_table_or_list_does_not_close_the_hidden_element(self):  # a belso td / li nem a kulsot zarja le
        self.check(('<table><tr><td>A</td><td style="display:none">hidden<table><tr><td>hidden</td></tr></table>hidden</td><td>shown</table>',"A shown"),
                   ('<ul><li>A<li style="display:none">hidden<ul><li>hidden</ul>hidden<li>shown</ul>',"A\nshown"),
                   ('<ol><li>A<li style="display:none">hidden<ol><li>hidden</ol>hidden<li>shown</ol>',"A\nshown"))

    def test_hidden_element_closed_by_its_parent(self):
        self.check(('<table><tr><td>A</td><td><div style="display:none">hidden</td><td>shown</td></tr></table>',"A shown"),
                   ('<div><b>A</b><span style="display:none">hidden</div>shown',"A\nshown"),
                   ('<p><b>A</b><span style="display:none">hidden<p>shown',"A\n\nshown"))

    def test_text_outside_the_cells_of_a_hidden_table(self):  # a bongeszo kiemeli a tablazatbol, tehat latszik
        self.check(('<b>A</b><table style="display:none">outside<tr><td>hidden</td></tr></table>shown',"Aoutsideshown"))

    def test_only_the_next_text_is_hidden_by_the_font_size(self):  # a belso elem felulirhatja
        self.check(('<b>A</b><div style="font-size:0">hidden<span style="font-size:14px">B</span></div>',"A\nB"))

    def test_style_of_void_elements_comments_and_end_tags(self):  # az utanuk allo szoveg lathato
        self.check(('<img style="display:none">text',"text"),('<b>a</b><input style="display:none">text',"atext"),
                   ('<!-- style="display:none" -->text',"text"),('<b>a</b></div style="display:none">text',"a\ntext"))

    def test_line_breaks_of_hidden_elements(self):
        self.check(('<b>vi</b><div style="display:none">hidden</div>agra',"viagra"),                  # display:none: nincs doboza, nem tor sort
                   ('<b>a</b><br style="display:none">b',"ab"),('<b>a</b><hr style="display:none">b',"ab"),
                   ('<b>a</b><div style="display:none">hidden<br>hidden<div>hidden</div></div>b',"ab"),
                   ('<p>a<div style="display:none">hidden</div>b',"a\n\nb"),                          # de a nyitott <p>-t lezarja
                   ('<b>a</b><div style="visibility:hidden">hidden</div>b',"a\nb"),                   # a tobbi rejtett elem helyet foglal
                   ('<b>a</b><div style="visibility:hidden">hidden<div>hidden</div></div>b',"a\nb"),
                   ('<b>a</b><div style="font-size:0">hidden</div>b',"a\nb"),('<b>a</b><div style="opacity:0">hidden</div>b',"a\nb"),
                   ('<b>a</b><br style="visibility:hidden">b',"a\nb"))

class TestPreheader(HtmlTestCase):
    # a level eleji (lathato szoveg elotti) rejtett elonezeti szoveg [...] kozott megmarad
    def test_kept_before_the_first_visible_text(self):
        self.check(('<div style="display:none">Preview text</div><p>Body</p>',"[Preview text]\n\nBody"),
                   ('<span style="display:none">Preview text</span>Body',"[Preview text] Body"),
                   ('<div style="visibility:hidden">Preview text</div>Body',"[Preview text]\nBody"),
                   ('<div style="display:none">One</div><div style="display:none">Two</div>Body',"[One]\n[Two]\nBody"),
                   ('<!DOCTYPE html><html><head><title>T</title><style>p{}</style></head>\n<body>\n<div style="display:none;max-height:0px">Preview text</div>\n'
                    '<table><tr><td>Body</td></tr></table></body></html>',"[Preview text]\nBody"))

    def test_not_kept_after_visible_text(self):
        self.check(('<p>Body</p><div style="display:none">Preview text</div>',"Body"),
                   ('<div style="display:none">Preview text</div><p>Body</p><div style="display:none">hidden</div>',"[Preview text]\n\nBody"))

    def test_only_display_none_and_visibility(self):
        self.check(('<div style="font-size:0">Preview text</div>Body',"Body"),('<div style="opacity:0">Preview text</div>Body',"Body"))

    def test_too_short(self):
        self.check(('<div style="display:none">ab</div>Body',"Body"),('<div style="display:none"> ab </div>Body',"Body"),
                   ('<div style="display:none">abc</div>Body',"[abc]\nBody"))

    def test_long_filler_is_not_a_preheader(self):  # osszesen legfeljebb 2000 byte
        hidden='<div style="display:none">%s</div>'
        self.assertEqual("["+"x"*2000+"]\nBody",self.text(hidden%("x"*2000)+"Body"))
        self.assertEqual("Body",self.text(hidden%("x"*2001)+"Body"))
        self.assertEqual("[Pre]\n["+"y"*1997+"]\nBody",self.text(hidden%"Pre"+hidden%("y"*1997)+"Body"))
        self.assertEqual("[Pre]\nBody",self.text(hidden%"Pre"+hidden%("y"*1998)+"Body"))

    def test_teams_card_data_is_dropped(self):
        self.check(('<div style="display:none" class="SignedAdaptiveCard">AAAABBBBCCCC</div>Body',"Body"))

class TestUrls(unittest.TestCase):
    # az URL-lista csak debug modban keszul, a kimenet vegere kerul
    def urls(self,html):
        return [item[6:].decode("utf-8") for item in html2text(html.encode("utf-8"),True)[1] if item.startswith(b"\nURL: ")]
    def check(self,html,*expected):
        with self.subTest(html=html): self.assertEqual(list(expected),self.urls(html))

    def test_link(self):
        self.check('<a href="http://a.example/1">x</a>',"http://a.example/1")
        self.check("<a href='http://a.example/1'>x</a>","http://a.example/1")
        self.check("<a href=http://a.example/1>x</a>","http://a.example/1")
        self.check('<A HREF = "http://a.example/1" >x</A>',"http://a.example/1")
        self.check('<a class="x" href=" http://a.example/1 ">x</a>',"http://a.example/1")
        self.check('<a href="http://a.example/?a=1&amp;b=2">x</a>',"http://a.example/?a=1&b=2")

    def test_other_tags(self):
        self.check('<area href="http://a.example/a"><base href="http://a.example/b"><link href="http://a.example/l"><iframe src="http://a.example/i"></iframe>'
                   '<frame src="http://a.example/f"><form action="http://a.example/act">',
                   "http://a.example/a","http://a.example/b","http://a.example/l","http://a.example/i","http://a.example/f","http://a.example/act")

    def test_not_a_link(self):
        self.check('<img src="http://a.example/i.png">')
        self.check('<a data-href="http://a.example/d" xhref="http://a.example/x">x</a>')
        self.check('<a href="">x</a><a>y</a>')
        self.check('</a href="http://a.example/z">')

    def test_each_url_once_in_the_order_of_appearance(self):
        self.check('<a href="http://a.example/1">x</a><a href="http://a.example/2">y</a><a href="http://a.example/1">z</a>',"http://a.example/1","http://a.example/2")

    def test_long_url_is_cut(self):
        self.check('<a href="http://a.example/%s">x</a>'%("p"*200),("http://a.example/"+"p"*200)[:128])

    def test_text_is_the_same_as_without_debug(self):
        html=b'<p>a <a href="http://a.example/1">link</a></p>'
        self.assertEqual(b"a link",html2text(html))
        self.assertEqual(b"a link",html2text(html,True)[0])

class TestHtmlPayload(unittest.TestCase):
    RU="Привет мир"
    def html(self,data,charset=None,ctyp="text/html"):
        return decode_payload(data,ctyp,charset)

    def test_entities(self):
        for html,expected in ((b"<p>a &amp; b &lt;c&gt; &quot;d&quot;</p>",'a & b <c> "d"'),
                              (b"<p>&#337; &#x151; &eacute; &euro;</p>","ő ő é €"),
                              (b"<p>caf&eacute</p>","café"),                                         # pontosvesszo nelkul
                              (b"<p>a&nbsp;b</p>","a b"),
                              (b"<p>&#150; &#153;</p>","– ™"),                                       # a 0x80..0x9F kodok cp1252 szerint
                              (b"<p>a&shy;b&#8203;c</p>","abc"),                                     # lathatatlan karakterek
                              (b'<div style="display:none">Pre&amp;view</div>Body',"[Pre&view]\nBody")):
            with self.subTest(html=html): self.assertEqual(expected,self.html(html))

    def test_mime_charset(self):
        self.assertEqual(self.RU,self.html(("<p>%s</p>"%self.RU).encode("koi8-r"),"koi8-r"))
        self.assertEqual(self.RU,self.html(("<p>%s</p>"%self.RU).encode("utf-8"),"utf-8"))

    def test_meta_charset(self):
        for html in ('<html><head><meta charset="koi8-r"></head><body>%s</body></html>',
                     '<html><head><META http-equiv="Content-Type" content="text/html; charset=koi8-r"></head><body>%s</body></html>',
                     '<html><head><meta charset = "koi8-r"></head><body>%s</body></html>',        # whitespace az = korul
                     "<html><head><meta charset=koi8-r></head><body>%s</body></html>",
                     '<meta charset="koi8-r"><p>%s</p>'):                                           # <body> nelkul: az elso 512 byte-ban
            with self.subTest(html=html): self.assertEqual(self.RU,self.html((html%self.RU).encode("koi8-r")))

    def test_meta_charset_replaces_the_mime_charset(self):
        self.assertEqual(self.RU,self.html(('<meta charset="koi8-r"><p>%s</p>'%self.RU).encode("koi8-r"),"iso-8859-1"))

    def test_empty_meta_charset_keeps_the_mime_charset(self):
        for value in ("","{{cs}}"):  # ures, sablonban maradt
            with self.subTest(value=value): self.assertEqual(self.RU,self.html(('<meta charset="%s"><p>%s</p>'%(value,self.RU)).encode("koi8-r"),"koi8-r"))

    def test_bom_wins(self):
        self.assertEqual(self.RU,self.html(b"\xef\xbb\xbf"+('<meta charset="koi8-r"><p>%s</p>'%self.RU).encode("utf-8")))
        self.assertEqual(self.RU,self.html(("\ufeff<p>%s</p>"%self.RU).encode("utf-16-le"),"iso-8859-1"))

    def test_utf16_html(self):
        self.assertEqual(self.RU,self.html(("<p>%s</p>"%self.RU).encode("utf-16"),"utf-16"))

    def test_html_document_labelled_as_plain_text(self):
        self.assertEqual("a\nb",self.html(b"<html><head></head><body>a<br>b</body></html>","utf-8","text/plain"))
        self.assertEqual("a<br>b & <b>c</b>",self.html(b"a<br>b &amp; <b>c</b>","utf-8","text/plain"))  # sima szovegben a tag nem tag

class TestParseHtmlhead(unittest.TestCase):
    def test_charset(self):
        for head,expected in ((b'<meta charset="utf-8">',"utf-8"),(b"<META CHARSET=UTF-8>","utf-8"),(b"<meta charset='koi8-r'/>","koi8-r"),
                              (b'<meta charset=" utf-8 ">',"utf-8"),(b'<meta charset="utf-8;">',"utf-8"),
                              (b'<meta http-equiv="Content-Type" content="text/html; charset=windows-1250">',"windows-1250"),
                              (b'<meta charset="koi8-r" name="x">',"koi8-r"),                        # a zaro idezojelig tart
                              (b'<meta content="text/html;charset = iso-8859-2">',"iso-8859-2"),
                              (b'<title>x</title><meta charset="a"><meta charset="b">',"a")):       # az elso szamit
            with self.subTest(head=head): self.assertEqual(expected,parse_htmlhead(head,"default"))

    def test_no_charset(self):  # marad a kapott (MIME) kodlap
        for head in (b"",b'<meta name="x" content="y">',b'<meta charset="">',b'<meta charset="{{cs}}">',b"<title>charset=x</title>",b'<p charset="x">'):
            with self.subTest(head=head):
                self.assertEqual("default",parse_htmlhead(head,"default"))
                self.assertIsNone(parse_htmlhead(head))

class TestBrokenHtml(HtmlTestCase):
    HTML=('<!DOCTYPE html><html><head><title>T</title><style>p{}</style><meta charset="utf-8"></head><body><!-- c --><div style="display:none">pre'
          '<b>x</b></div><p class="a>b" id=x>text <a href=\'http://a.example/\'>link</a><br/>line<table><tr><td style="font-size:0">h<td>cell</table>'
          '<pre>\na\nb</pre><script>if(a<b){}</script><o:p></o:p></ x></body></html>')

    def test_truncated_html_does_not_raise(self):  # barhol vagva: a ket tagveg-kereso is egyezik (lasd text())
        for i in range(len(self.HTML)+1): self.text(self.HTML[:i])
        self.assertEqual("[pre]\n\ntext link\nline\n\ncell\na\nb",self.text(self.HTML))

    def test_binary_data_does_not_raise(self):
        data=b"<p>"+bytes(range(256))+b"</p><a href=\xff\xfe>"+bytes(range(255,-1,-1))
        self.assertEqual(html2text(data),html2text(data,True)[0])

    def test_deep_nesting_in_a_hidden_element(self):  # a rejtett reszben csak 200 nyitott taget kovet (ne legyen negyzetes)
        html='<b>A</b><div style="display:none">%shidden%s</div>shown'
        self.assertEqual("Ashown",self.text(html%("<div>"*150,"</div>"*150)))
        self.assertNotIn("hidden",self.text(html%("<div>"*300,"</div>"*300)))

if __name__=="__main__":
    unittest.main()
