//! html.unescape (Python stdlib), html2text, parse_htmlhead
//! (az URL-kinyeres - LINK_ATTRS / html_extract_attr - nincs portolva: a Python csak a debug kimenetbe teszi, a szovegbe nem)

use crate::tables;
use crate::util::*;
use std::collections::{HashMap, HashSet};
use std::sync::OnceLock;

struct HtmlTables {
    html5: HashMap<&'static str, &'static str>,
    invalid_charrefs: HashMap<u32, &'static str>,
    invalid_codepoints: HashSet<u32>,
}

fn tbl() -> &'static HtmlTables {
    static T: OnceLock<HtmlTables> = OnceLock::new();
    T.get_or_init(|| HtmlTables {
        html5: tables::HTML5.iter().copied().collect(),
        invalid_charrefs: tables::HTML_INVALID_CHARREFS.iter().copied().collect(),
        invalid_codepoints: tables::HTML_INVALID_CODEPOINTS.iter().copied().collect(),
    })
}

/// html.unescape() - a Python 3.9 implementacio pontos megfeleloje
pub fn unescape(s: &str) -> String {
    if !s.contains('&') {
        return s.to_string();
    }
    let t = tbl();
    let b = s.as_bytes();
    let mut out = String::with_capacity(s.len());
    let mut last = 0; // az utolso, mar kiirt pozicio utan
    let mut i = 0;
    while let Some(amp) = find(b, b"&", i) {
        let j = amp + 1;
        // _charref = &(#[0-9]+;?|#[xX][0-9a-fA-F]+;?|[^\t\n\f <&#;]{1,32};?)
        let mut end = None; // a match vege (byte index)
        let mut repl = String::new();
        if j < b.len() && b[j] == b'#' {
            let (hex, ds) = if j + 1 < b.len() && b[j + 1].is_ascii_digit() {
                (false, j + 1)
            } else if j + 2 < b.len() && (b[j + 1] == b'x' || b[j + 1] == b'X') && b[j + 2].is_ascii_hexdigit() {
                (true, j + 2)
            } else {
                (false, usize::MAX)
            };
            if ds != usize::MAX {
                let mut k = ds;
                while k < b.len() && (if hex { b[k].is_ascii_hexdigit() } else { b[k].is_ascii_digit() }) {
                    k += 1;
                }
                let digits = &s[ds..k];
                let e = if k < b.len() && b[k] == b';' { k + 1 } else { k };
                end = Some(e);
                // int(...) - tulcsordulas: biztosan > 0x10FFFF
                let num: u64 = {
                    let d = digits.trim_start_matches('0');
                    if d.len() > 10 { u64::MAX } else if d.is_empty() { 0 } else { u64::from_str_radix(d, if hex { 16 } else { 10 }).unwrap_or(u64::MAX) }
                };
                if num <= u32::MAX as u64 && t.invalid_charrefs.contains_key(&(num as u32)) {
                    repl.push_str(t.invalid_charrefs[&(num as u32)]);
                } else if (0xd800..=0xdfff).contains(&num) || num > 0x10ffff {
                    repl.push('\u{fffd}');
                } else if t.invalid_codepoints.contains(&(num as u32)) {
                } else {
                    repl.push(char::from_u32(num as u32).unwrap());
                }
            }
        } else {
            // nevesitett: [^\t\n\f <&#;]{1,32};?
            let mut k = j;
            let mut n = 0;
            for (ci, c) in s[j..].char_indices() {
                if n == 32 || matches!(c, '\t' | '\n' | '\x0c' | ' ' | '<' | '&' | '#' | ';') {
                    k = j + ci;
                    break;
                }
                n += 1;
                k = j + ci + c.len_utf8();
            }
            if n > 0 {
                let e = if k < b.len() && b[k] == b';' { k + 1 } else { k };
                end = Some(e);
                let name = &s[j..e];
                if let Some(v) = t.html5.get(name) {
                    repl.push_str(v);
                } else {
                    // a leghosszabb illeszkedo nev (x = len-1 .. 2)
                    let idx: Vec<usize> = name.char_indices().map(|(i, _)| i).collect();
                    let mut found = false;
                    for x in (2..idx.len()).rev() {
                        if let Some(v) = t.html5.get(&name[..idx[x]]) {
                            repl.push_str(v);
                            repl.push_str(&name[idx[x]..]);
                            found = true;
                            break;
                        }
                    }
                    if !found {
                        repl.push('&');
                        repl.push_str(name);
                    }
                }
            }
        }
        match end {
            Some(e) => {
                out.push_str(&s[last..amp]);
                out.push_str(&repl);
                last = e;
                i = e;
            }
            None => i = amp + 1,
        }
    }
    out.push_str(&s[last..]);
    out
}

fn re_meta_charset() -> &'static regex::bytes::Regex {
    static R: OnceLock<regex::bytes::Regex> = OnceLock::new();
    R.get_or_init(|| regex::bytes::Regex::new(r"charset[\t\n\x0b\x0c\r ]*=").unwrap())
}

/// parse_htmlhead(): <meta ... charset = XXX> a <body> elotti reszben
pub fn parse_htmlhead(data: &[u8], charset: Option<String>) -> Option<String> {
    for ret in data.split(|&b| b == b'<') {
        let tag = match ret.iter().position(|&b| b == b'>') {
            Some(p) => &ret[..p],
            None => ret,
        };
        if tag.len() < 4 || !tag[..4].eq_ignore_ascii_case(b"meta") {
            continue;
        }
        let tag = blower(tag);
        if let Some(m) = re_meta_charset().find(&tag) {
            let mut cs = String::new();
            for &c in &tag[m.end()..] {
                if c <= 32 {
                    continue;
                }
                if c == 34 || c == 39 {
                    if !cs.is_empty() {
                        break;
                    }
                    continue;
                }
                if !(c == b'_' || c == b'-' || c.is_ascii_digit() || c.is_ascii_lowercase()) {
                    break;
                }
                cs.push(c as char);
            }
            if !cs.is_empty() {
                return Some(cs);
            }
        }
    }
    charset
}

/// tag_type(): (-1=endtag 0=selfclosing 1=nyito, nev)
fn tag_type(tag: &[u8]) -> (i32, &[u8]) {
    if tag.first() == Some(&b'!') {
        return (0, b"!");
    }
    if tag.first() == Some(&b'?') {
        return (0, b"?");
    }
    let mut closing = false;
    let mut odd = false;
    let mut ns = 0;
    let mut ne = 0; // a nev: tag[ns..ne]
    let mut started = false;
    for (i, &c) in tag.iter().enumerate() {
        if c == 47 {
            if started {
                break;
            }
            closing = true;
            continue;
        }
        if c <= 32 {
            if !started {
                continue;
            }
            break;
        }
        if !(97..=122).contains(&c) {
            // csak betuk: a szamjegyek szandekosan kimaradnak (h1..h6 -> "h", igy egyben ellenorizheto)
            odd = true;
            break;
        }
        if !started {
            started = true;
            ns = i;
        }
        ne = i + 1;
    }
    if odd && started {
        // a betuk utan nem er veget a nev (<style="x">, <br<br>, <o:p>, <h7>): a bongeszonek ez egy masik, ismeretlen elem, a neve
        // whitespace-ig / '/'-ig tart. Kivetel: h1..h6 -> "h"
        let rest = &tag[ne..];
        let heading = &tag[ns..ne] == b"h" && matches!(rest[0], b'1'..=b'6') && matches!(rest.get(1), None | Some(b' ' | b'/' | b'\t' | b'\n' | b'\r' | 0x0c));
        if !heading {
            ne += rest.iter().take_while(|&&c| c > 32 && c != b'/').count();
        }
    }
    let name = &tag[ns..ne];
    if matches!(name, b"br" | b"area" | b"base" | b"meta" | b"col" | b"embed" | b"hr" | b"img" | b"input" | b"link" | b"param" | b"source" | b"track" | b"wbr") {
        return (0, name);
    }
    if closing {
        return (-1, name);
    }
    if tag.last() == Some(&b'/') {
        return (0, name);
    }
    (1, name)
}

/// a tag vege ('>' utan) q-tol, a HTML5 tokenizer szerint - az eml2str.py TAG_END_RE / html2text ciklusa:
/// whitespace: tab, LF, FF, CR, szokoz; a tag- es attributumnevben levo '=' es idezojel nem nyit semmit; az '=' utan
/// (whitespace utan) "idezett", 'idezett' vagy idezojel nelkuli ertek; lezaratlan idezet / '>' hianya: a data vege
#[inline]
fn tag_end(data: &[u8], mut q: usize) -> usize {
    #[derive(PartialEq)]
    enum St {
        TagName,
        BeforeName,
        Name,
        AfterName,
        BeforeValue,
        Unquoted,
    }
    let n = data.len();
    let mut st = St::TagName;
    while q < n {
        let c = data[q];
        q += 1;
        if c == b'>' {
            return q;
        }
        let ws = matches!(c, b' ' | b'\t' | b'\n' | b'\r' | 0x0c);
        st = match st {
            St::TagName if ws || c == b'/' => St::BeforeName,
            St::BeforeName if !(ws || c == b'/') => St::Name,
            St::Name if c == b'=' => St::BeforeValue,
            St::Name if ws => St::AfterName,
            St::Name if c == b'/' => St::BeforeName,
            St::AfterName if c == b'=' => St::BeforeValue,
            St::AfterName if c == b'/' => St::BeforeName,
            St::AfterName if !ws => St::Name,
            St::BeforeValue if c == b'"' || c == b'\'' => match memchr::memchr(c, &data[q..]) {
                Some(e) => {
                    q += e + 1;
                    St::BeforeName // idezet vege, johet a kovetkezo attributum
                }
                None => return n,
            },
            St::BeforeValue if !ws => St::Unquoted,
            St::Unquoted if ws => St::BeforeName,
            other => other,
        };
    }
    n
}

/// html2text() (debug=False valtozat)
pub fn html2text(data: &[u8]) -> Vec<u8> {
    let n = data.len();
    let mut p = 0;
    loop {
        let Some(start) = find(data, b"<", p) else { return data.to_vec() };
        p = start;
        if p + 2 < n && (matches!(data[p + 1], b'/' | b'!' | b'?') || data[p + 1].is_ascii_alphabetic()) {
            break;
        }
        p += 1; // mint a kesobbi tag-eknel: a sima '<' a szoveg resze
    }
    let mut text: Vec<u8> = Vec::with_capacity(n / 2);
    text.extend_from_slice(&data[..p]);
    let mut tlen = 0usize;
    let mut tagbuf: Vec<u8> = Vec::new();
    let mut pre = false; // <pre> (eml2str.PRE_TAGS) belsejeben vagyunk
    let mut in_p = false; // nyitott <p> (a P_CLOSERS blokk-elemek implicit lezarjak)
    let mut hs: Vec<Vec<u8>> = Vec::new(); // a rejtett elem es a benne nyitott tagek (lasd eml2str.HIDE_ENDERS), ures: nem vagyunk rejtett reszben
    let mut hbox = false; // a rejtett elem helyet foglal (visibility:hidden), tehat a hatarai sortoresek
    let mut plen = 0usize; // a [...] kozott megtartott preheader eddigi hossza

    while p < n {
        let mut q = p + 1;
        if data[p..].starts_with(b"<!--") {
            q = find(data, b"-->", p).unwrap_or(p + 1);
        }
        let c = data.get(p + 1).copied();
        if c == Some(b'!') || c == Some(b'?') || (c == Some(b'/') && !data.get(p + 2).is_some_and(|b| b.is_ascii_alphabetic())) {
            // <!...>, <?...>, </ + nem betu: (bogus) comment, az elso '>'-ig, idezojelektol fuggetlenul
            q = find(data, b">", q).map_or(n, |e| e + 1);
        } else {
            q = tag_end(data, q);
        }
        let rawtag: &[u8] = if q >= 1 && q - 1 > p + 1 { &data[p + 1..q - 1] } else { b"" };
        tagbuf.clear();
        tagbuf.extend(rawtag.iter().map(|b| b.to_ascii_lowercase()));
        let tag = &tagbuf[..];
        let (tt, ttag) = tag_type(tag);
        let in_block = tt > 0 && matches!(ttag, b"style" | b"script" | b"title" | b"svg" | b"annotation");
        let pre_tag = matches!(ttag, b"pre" | b"textarea" | b"listing" | b"xmp");
        if pre_tag {
            pre = tt > 0;
        }

        // a kovetkezo tag
        let mut np = find(data, b"<", q);
        loop {
            let Some(x) = np else { break };
            if x + 2 >= n {
                np = None;
                break;
            }
            let mut x = x;
            if in_block {
                let el = 2 + ttag.len();
                let end = (x + el).min(n);
                let cand = &data[x..end];
                if cand.len() == el && cand[0] == b'<' && cand[1] == b'/' && cand[2..].eq_ignore_ascii_case(ttag) {
                    break;
                }
                if data[x..].starts_with(b"<![CDATA[") {
                    if let Some(pp) = find(data, b"]]>", x) {
                        if pp > 0 {
                            x = pp;
                        }
                    }
                }
            } else {
                let c = data[x + 1];
                if c == 47 || c == 33 || c.is_ascii_alphabetic() || c == 63 {
                    break;
                }
            }
            np = find(data, b"<", x + 1);
        }
        p = np.unwrap_or(n);

        // rejtett szoveg: hidden = a kovetkezo tagig tarto szoveg nem latszik
        let mut hidden = false;
        let mut sub = false; // az elem teljes tartalma rejtett, nem csak a kovetkezo tagig
        let mut none = false; // display:none
        let mut nobox = !hs.is_empty(); // a tag nem jelenik meg: nem tor sort es nem tesz szokozt
        let mut adaptive = false; // ms teams hidden base64 data (csak rejtett szovegnel szamit)
        if tt >= 0 && contains(tag, b"style") && !matches!(ttag, b"!" | b"?") {
            // minden whitespace torlese (tag.translate(None, b' \t\n\r\x0b\x0c')): display : none, display:\tnone, es a
            // sortoressel szettort stilus is (a Postfix pl. 990 karakternel CRLF+szokozzel tordel: font-s\n ize:1px)
            let tag2: Vec<u8> = tag.iter().copied().filter(|&b| !is_bws(b)).collect();
            none = contains(&tag2, b"display:none");
            if tt == 0 {
                nobox = nobox || none; // void elem (br, hr, img, input...): a stilusa csak onmagara vonatkozik
            } else {
                // a backface-visibility:hidden nem rejt el semmit
                sub = none || (contains(&tag2, b"visibility:hidden") && contains(&replace(&tag2, b"backface-visibility", b""), b"visibility:hidden"));
                hidden = sub || font_size_hidden(&tag2) || max_height_hidden(&tag2) || contains(&tag2, b"mso-hide:all") || opacity_hidden(&tag2);
            }
            adaptive = contains(&tag2, b"signedadaptivecard");
        }
        if !hs.is_empty() {
            let first = hs[0].as_slice();
            if tt > 0 {
                if (hide_ender(first, ttag) && !hs.iter().any(|t| matches!(t.as_slice(), b"table" | b"ul" | b"ol")))
                    || (in_p && matches!(first, b"span" | b"label") && hide_ender(b"p", ttag))
                {
                    hs.clear(); // implicit lezaras (a <p>-vel egyutt a benne nyitott span is lezarul)
                    nobox = false;
                } else if hs.len() < 200 {
                    hs.push(ttag.to_vec()); // korlat: rosszindulatu, nagyon mely egymasba agyazasnal se legyen negyzetes
                }
            } else if tt < 0 {
                if let Some(i) = hs.iter().rposition(|t| t == ttag) {
                    hs.truncate(i); // a benne lezaratlanul maradt tagekkel egyutt
                    if hs.is_empty() {
                        nobox = !hbox; // a rejtett elem sajat zaro tagje
                    }
                } else if is_inline_tag(first) || !(is_inline_tag(ttag) || ttag == b"p") {
                    hs.clear(); // kivul nyitott elem zarodik (blokkot a </b>, </p> nem zar le)
                    nobox = false;
                }
            }
        }
        if sub && hs.is_empty() {
            hs.push(ttag.to_vec());
            hbox = !none;
            nobox = none;
        }
        if !hs.is_empty() {
            // a cellan kivuli szoveget a bongeszo kiemeli a tablazatbol: lathato
            hidden = !matches!(hs[0].as_slice(), b"table" | b"tbody" | b"tr") || hs.iter().any(|t| matches!(t.as_slice(), b"td" | b"th"));
        }

        if in_block {
            continue;
        }

        let txt = &data[q.min(p)..p];

        // sortores-jelolok a bongeszo (innerText) szerint, lasd eml2str.BLOCK_TAGS: <br> sortores (a </br> is), p bekezdeshatar
        // (ures sor), a tobbi blokk-elem nyito es zaro tagje blokkhatar (sortores); a futamokat a vegen a render_breaks() oldja fel
        if nobox {
            if in_p && tt >= 0 && hide_ender(b"p", ttag) {
                text.extend_from_slice(b"<P>"); // a nem latszo blokk is lezarja a nyitott <p>-t
                in_p = false;
            } else if hs.is_empty() && tt < 0 && plen > 0 && tlen == 0 && !is_inline_tag(ttag) {
                text.extend_from_slice(b"<B>"); // a [preheader] blokk utan uj sor
            }
        } else if ttag == b"br" {
            text.extend_from_slice(b"<BR>");
        } else if ttag == b"p" {
            text.extend_from_slice(b"<P>");
            in_p = tt > 0;
        } else if pre_tag || is_block_tag(ttag) {
            if in_p && tt >= 0 && closes_p(ttag) {
                // a nyito blokk-tag implicit lezarja a <p>-t (eml2str.P_CLOSERS)
                text.extend_from_slice(b"<P>");
                in_p = false;
            } else {
                text.extend_from_slice(b"<B>");
            }
        } else if is_space_tag(ttag) {
            // az inline (phrasing) elemek, a kommentek es az ismeretlen tagek nem torik meg a szot: vi<!-- x -->agra = viagra,
            // acco<wbr>unt, vi<x></x>agra; a tobbi ismert tag (cellak, form-vezerlok...) szokozt tesz
            text.push(b' ');
        }

        if hidden {
            if adaptive || contains(tag, b"signedadaptivecard") {
                continue;
            }
            // preview header; a hosszu toltelekszoveg nem az
            if !hs.is_empty() && tlen == 0 && plen + txt.len() <= 2000 && bstrip(txt).len() >= 3 {
                plen += txt.len();
                text.push(b'[');
                text.extend_from_slice(txt);
                text.extend_from_slice(b"] ");
            }
            continue;
        }

        if pre {
            // whitespace-megorzo elem: a sorvegek sortoresek (<BR>); a nyito tag utani elso sorveg a HTML szerint nem szamit
            let mut t = txt;
            if tt > 0 && pre_tag {
                if t.starts_with(b"\r\n") {
                    t = &t[2..];
                } else if t.starts_with(b"\n") {
                    t = &t[1..];
                }
            }
            let mut conv: Vec<u8> = Vec::with_capacity(t.len() + 16);
            for &b in t {
                if b == b'\n' {
                    conv.extend_from_slice(b"<BR>");
                } else {
                    conv.push(b);
                }
            }
            tlen += bstrip(&conv).len();
            text.extend_from_slice(&conv);
        } else {
            text.extend_from_slice(txt);
            tlen += bstrip(txt).len();
        }
    }

    let joined = bjoin_ws(&text);
    bstrip(&render_breaks(&joined)).to_vec()
}

/// eml2str.BLOCK_TAGS a PRE_TAGS nelkul: blokk-elemek, a nyito es zaro tagjuk blokkhatar (sortores)
fn is_block_tag(t: &[u8]) -> bool {
    matches!(
        t,
        b"div" | b"tr" | b"table" | b"thead" | b"tbody" | b"tfoot" | b"caption" | b"ul" | b"ol" | b"li" | b"dl" | b"dt" | b"dd" | b"h" | b"blockquote" | b"hr" | b"address" | b"article" | b"aside" | b"section" | b"header" | b"footer"
            | b"nav" | b"main" | b"figure" | b"figcaption" | b"form" | b"fieldset" | b"legend" | b"details" | b"summary" | b"center" | b"dir"
            | b"menu" | b"dialog" | b"hgroup" | b"select" | b"option" | b"optgroup" | b"html" | b"head" | b"body"
    )
}

/// eml2str.INLINE_TAGS: soron beluli elemek (es kommentek), nem torik meg a szot
fn is_inline_tag(t: &[u8]) -> bool {
    matches!(
        t,
        b"wbr" | b"span" | b"a" | b"b" | b"i" | b"u" | b"em" | b"strong" | b"abbr" | b"font" | b"s" | b"strike" | b"small" | b"big" | b"tt"
            | b"sub" | b"sup" | b"code" | b"kbd" | b"samp" | b"var" | b"cite" | b"q" | b"dfn" | b"mark" | b"ins" | b"del" | b"bdi" | b"bdo"
            | b"time" | b"data" | b"label" | b"nobr" | b"acronym" | b"blink" | b"img" | b"!" | b"?" | b"style" | b"script" | b"title"
            | b"meta" | b"link" | b"base"
    )
}

/// eml2str.SPACE_TAGS a br, p es a blokk-elemek nelkul (azok sortorest adnak): szokoz kerul a helyukre
fn is_space_tag(t: &[u8]) -> bool {
    matches!(
        t,
        b"annotation" | b"applet" | b"area" | b"audio" | b"basefont" | b"bgsound" | b"button" | b"canvas" | b"col" | b"colgroup" | b"datalist"
            | b"embed" | b"frame" | b"frameset" | b"iframe" | b"input" | b"map" | b"marquee" | b"math" | b"meter" | b"noframes" | b"noscript"
            | b"object" | b"output" | b"param" | b"picture" | b"plaintext" | b"progress" | b"rp" | b"rt" | b"ruby" | b"slot" | b"source"
            | b"svg" | b"td" | b"template" | b"th" | b"track" | b"video"
    )
}

/// eml2str.HIDE_ENDERS: a tag nyito tagje implicit lezarja-e a (rejtett) elem-et
fn hide_ender(elem: &[u8], tag: &[u8]) -> bool {
    match elem {
        b"p" => tag == b"p" || closes_p(tag),
        b"td" | b"th" => matches!(tag, b"td" | b"th" | b"tr" | b"tbody"),
        b"tr" => matches!(tag, b"tr" | b"tbody"),
        b"li" => tag == b"li",
        _ => false,
    }
}

/// eml2str.max_height_hidden(): az utolso max-height nulla-e (`max-height:0*\.?0+(?![0-9.%])`)
fn max_height_hidden(tag: &[u8]) -> bool {
    let Some(p) = memchr::memmem::rfind(tag, b"max-height:") else { return false };
    let zeros = |d: &[u8]| d.iter().take_while(|&&b| b == b'0').count();
    let mut d = &tag[p + 11..];
    let mut n = zeros(d);
    d = &d[n..];
    if d.first() == Some(&b'.') {
        n = zeros(&d[1..]);
        d = &d[1 + n..];
    }
    n > 0 && !matches!(d.first(), Some(b'0'..=b'9' | b'.' | b'%'))
}

/// eml2str.P_CLOSERS: a nyito tagjuk implicit lezarja a nyitott <p>-t (HTML parser: "close a p element")
fn closes_p(t: &[u8]) -> bool {
    matches!(
        t,
        b"div" | b"table" | b"ul" | b"ol" | b"li" | b"dl" | b"dt" | b"dd" | b"h" | b"blockquote" | b"hr" | b"address" | b"article" | b"aside" | b"section" | b"header" | b"footer" | b"nav" | b"main" | b"figure" | b"figcaption" | b"form"
            | b"fieldset" | b"details" | b"summary" | b"center" | b"dir" | b"menu" | b"dialog" | b"hgroup" | b"pre" | b"listing" | b"xmp"
    )
}

/// eml2str._NL_RE / _nl_count(): a sortores-jelolok futama (koztuk / korulottuk a whitespace-osszevonas utani egy szokoz) ->
/// annyi \n, ahany <BR>, plusz 2, ha van <P>, kulonben 1, ha van <B> (az egymas melletti blokkhatarok nem adodnak ossze)
fn render_breaks(s: &[u8]) -> Vec<u8> {
    let n = s.len();
    let mut out = Vec::with_capacity(n);
    let mut i = 0;
    while i < n {
        let mut j = if s[i] == b' ' { i + 1 } else { i };
        let (mut brs, mut p, mut blk) = (0usize, false, false);
        loop {
            if s[j..].starts_with(b"<BR>") {
                brs += 1;
                j += 4;
            } else if s[j..].starts_with(b"<P>") {
                p = true;
                j += 3;
            } else if s[j..].starts_with(b"<B>") {
                blk = true;
                j += 3;
            } else {
                break;
            }
            if j < n && s[j] == b' ' {
                j += 1;
            }
        }
        if brs > 0 || p || blk {
            let k = brs + if p { 2 } else if blk { 1 } else { 0 };
            out.resize(out.len() + k, b'\n');
            i = j;
        } else {
            out.push(s[i]);
            i += 1;
        }
    }
    out
}

/// eml2str.opacity_hidden(): az (utolso) `opacity:` erteke < 0.5 (a `%` alak is); az ertek az
/// `opacity:([0-9]*\.?[0-9]+)(%?)` regex szerint
fn opacity_hidden(tag: &[u8]) -> bool {
    let mut last: Option<f64> = None;
    let mut i = 0;
    while let Some(p) = find(tag, b"opacity:", i) {
        let s = p + 8;
        i = s;
        let mut e = s;
        while e < tag.len() && tag[e].is_ascii_digit() {
            e += 1;
        }
        let mut end = e; // a szam vege
        if e < tag.len() && tag[e] == b'.' && e + 1 < tag.len() && tag[e + 1].is_ascii_digit() {
            end = e + 1;
            while end < tag.len() && tag[end].is_ascii_digit() {
                end += 1;
            }
        } else if e == s {
            continue; // nincs szam
        }
        let mut v: f64 = std::str::from_utf8(&tag[s..end]).unwrap().parse().unwrap();
        if tag.get(end) == Some(&b'%') {
            v /= 100.0;
            end += 1;
        }
        last = Some(v);
        i = end;
    }
    last.is_some_and(|v| v < 0.5)
}

/// eml2str.font_size_hidden(): az (utolso) `font-size:` erteke px-re valtva <= 2 (regex: `font-size:([0-9]*\.?[0-9]+)([a-z%]*)`);
/// egyseg nelkul csak a 0, ismeretlen egyseg: lathato
fn font_size_hidden(tag: &[u8]) -> bool {
    let mut last: Option<(f64, &[u8])> = None;
    let mut i = 0;
    while let Some(p) = find(tag, b"font-size:", i) {
        let s = p + 10;
        i = s;
        let mut e = s;
        while e < tag.len() && tag[e].is_ascii_digit() {
            e += 1;
        }
        let mut end = e;
        if e < tag.len() && tag[e] == b'.' && e + 1 < tag.len() && tag[e + 1].is_ascii_digit() {
            end = e + 1;
            while end < tag.len() && tag[end].is_ascii_digit() {
                end += 1;
            }
        } else if e == s {
            continue; // nincs szam
        }
        let v: f64 = std::str::from_utf8(&tag[s..end]).unwrap().parse().unwrap();
        let mut u = end;
        while u < tag.len() && (tag[u].is_ascii_lowercase() || tag[u] == b'%') {
            u += 1;
        }
        last = Some((v, &tag[end..u]));
        i = u;
    }
    match last {
        None => false,
        Some((v, b"")) => v == 0.0,
        Some((v, unit)) => {
            let f = match unit {
                b"px" => 1.0,
                b"pt" => 4.0 / 3.0,
                b"pc" | b"em" | b"rem" => 16.0,
                b"%" => 0.16,
                _ => return false,
            };
            v * f <= 2.0
        }
    }
}

/// bytes.replace(a, b)
pub fn replace(s: &[u8], a: &[u8], b: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(s.len());
    let mut i = 0;
    while let Some(p) = find(s, a, i) {
        out.extend_from_slice(&s[i..p]);
        out.extend_from_slice(b);
        i = p + a.len();
    }
    out.extend_from_slice(&s[i..]);
    out
}
