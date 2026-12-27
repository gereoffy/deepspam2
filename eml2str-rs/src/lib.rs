//! Az eml2str.py Rust portja: `eml2str(msg, ds2=True)` -> (subject, szoveg), a Pythonnal byte-ra azonos kimenettel.
//!
//! Nem portolt (az eml2str()-bol nem erheto el, vagy nalunk nincs telepitve): striprtf (helyette a beepitett durva
//! RTF kinyero fut, mint a Pythonban striprtf nelkul), docx, get_mimedata (es a MIME-hibalista), readfolder, decode_from.

#[cfg(feature = "python")]
mod python;
pub mod codec;
pub mod html;
pub mod mime;
pub mod rtf;
/// a Python codec-tablai: a build.rs generalja forditaskor a gen_tables.py-val
#[allow(dead_code)]
mod tables {
    include!(concat!(env!("OUT_DIR"), "/tables.rs"));
}
pub mod tnef;
pub mod transfer;
mod utf7;
mod util;

use codec::{ascii_compatible, charset_name, fix_chars, safe_decode, Errors};
use regex::Regex;
use rtf::PyErr;
use std::sync::OnceLock;
use util::*;

/// BOM-ok (a utf-32-le elobb, mint a vele azonosan kezdodo utf-16-le)
const BOMS: &[(&[u8], &str)] = &[
    (b"\xef\xbb\xbf", "utf-8"),
    (b"\xff\xfe\x00\x00", "utf-32-le"),
    (b"\x00\x00\xfe\xff", "utf-32-be"),
    (b"\xff\xfe", "utf-16-le"),
    (b"\xfe\xff", "utf-16-be"),
];

/// ICS_PROP_RE.match(): (nev, parameterek, ertek); a parameterben idezojelben kettospont is lehet: ALTREP="cid:..."
fn ics_prop(l: &[u8]) -> Option<(&[u8], &[u8], &[u8])> {
    if !l.first()?.is_ascii_alphabetic() {
        return None;
    }
    let n = l.iter().take_while(|&&b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_').count();
    let mut i = n;
    if l.get(i) == Some(&b';') {
        // a ':'-ig, az idezojeles reszeket atugorva
        while *l.get(i)? != b':' {
            i = if l[i] == b'"' { find(l, b"\"", i + 1)? + 1 } else { i + 1 };
        }
    }
    (l.get(i) == Some(&b':')).then(|| (&l[..n], &l[n..i], &l[i + 1..]))
}

/// parse_ics(): a DESCRIPTION vagy X-ALT-DESC (html) mezo, ha nincs (vagy ures), a SUMMARY; az emlekezteto (VALARM) nelkul
fn parse_ics(data: &[u8]) -> Vec<u8> {
    fn unesc(t: &[u8]) -> Vec<u8> {
        let mut out = Vec::with_capacity(t.len());
        let mut i = 0;
        while i < t.len() {
            if t[i] == b'\\' && i + 1 < t.len() && matches!(t[i + 1], b'\\' | b',' | b';' | b'n' | b'N') {
                out.push(if matches!(t[i + 1], b'n' | b'N') { b'\n' } else { t[i + 1] });
                i += 2;
            } else {
                out.push(t[i]);
                i += 1;
            }
        }
        out
    }
    // a hajtott sorok osszefuzese (a sor vegi szokoz a szoveg resze)
    let mut ics = Vec::with_capacity(data.len());
    let mut last = 0;
    for e in memchr::memchr_iter(b'\n', data) {
        if e >= last && matches!(data.get(e + 1), Some(b' ' | b'\t')) {
            let s = if e > last && data[e - 1] == b'\r' { e - 1 } else { e };
            ics.extend_from_slice(&data[last..s]);
            last = e + 2;
        }
    }
    ics.extend_from_slice(&data[last..]);

    let mut summary = Vec::new();
    let mut alarm = false;
    for line in ics.split(|&b| b == b'\n') {
        let Some((name, par, val)) = ics_prop(brstrip(line)) else { continue };
        if name == b"BEGIN" || name == b"END" {
            alarm = name == b"BEGIN" && val == b"VALARM";
        } else if alarm {
        } else if name == b"DESCRIPTION" || (name == b"X-ALT-DESC" && par == b";FMTTYPE=text/html") {
            let mut v = unesc(val);
            if name != b"DESCRIPTION" {
                v = html::html2text(&v);
            }
            if !bstrip(&v).is_empty() {
                return v;
            }
        } else if name == b"SUMMARY" && summary.is_empty() {
            summary = unesc(val);
        }
    }
    summary
}

/// a TNEF (winmail.dat) torzse utf-8-ban: html, kulonben rtf; ures, ha nincs benne torzs. None: az RTF nem dekodolhato
fn tnef_text(data: &[u8]) -> Option<Vec<u8>> {
    let Some(t) = tnef::parse_tnef_body(data) else { return Some(Vec::new()) };
    if let Some(h) = t.htmlbody.filter(|h| !h.is_empty()) {
        return Some(html::html2text(h.as_bytes()));
    }
    let Some(r) = t.rtfbody.filter(|r| !r.is_empty()) else { return Some(Vec::new()) };
    let cp = rtf::parse_rtfhead(&r, t.codepage.as_deref()).ok()?;
    let text = codec::decode_name(&r, &cp, Errors::Mixed).unwrap_or_else(|_| codec::decode_utf8(&r, Errors::Mixed));
    Some(rtf::rtf_to_text(&text, &rtf::rtf_hex_encoding(&cp)).ok()?.into_bytes())
}

/// decode_payload(data, ctyp, charset) -> dekodolt, megtisztitott szoveg
pub fn decode_payload(data: &[u8], ctyp: &str, charset: Option<&str>) -> Result<String, PyErr> {
    let mut charset: Option<String> = charset.map(str::to_string);
    let mut data: &[u8] = data;
    let mut bom = false;
    for &(b, cs) in BOMS {
        if data.starts_with(b) {
            data = &data[b.len()..];
            charset = Some(cs.to_string());
            bom = true;
            break;
        }
    }
    let mime_charset = charset.clone(); // a html <meta> felulirhatja (parse_htmlhead), a safe_decode-nak hintkent kell
    let owned: Vec<u8>;
    let ldata = blower(data);
    if ctyp == "text/calendar" || ctyp == "application/ics" {
        owned = parse_ics(data);
        data = &owned;
    } else if ctyp == "application/ms-tnef" {
        if let Some(t) = tnef_text(data) {
            if !t.is_empty() {
                charset = Some("utf-8".to_string());
            }
            owned = t;
            data = &owned;
        }
    } else if ctyp == "text/html"
        || ctyp == "text/xml"
        || ((ctyp != "text/plain" || contains(&ldata, b"</head>") || contains(&ldata, b"</br>"))
            && contains(&ldata, b"<")
            && (contains(&ldata, b"<body")
                || contains(&ldata, b"<img ")
                || contains(&ldata, b"<style")
                || contains(&ldata, b"<br>")
                || contains(&ldata, b"<center>")
                || contains(&ldata, b"<a href")))
    {
        // nincs <body>: a meta szinte mindig az elso 512 byte-ban van, csak ott keressuk (egesz tagokban)
        let p = find(&ldata, b"<body", 0).unwrap_or_else(|| ldata[..ldata.len().min(512)].iter().rposition(|&b| b == b'>').map_or(0, |i| i + 1));
        if p > 0 && !bom {
            charset = html::parse_htmlhead(&data[..p], charset);
        }
        let mut conv: Option<Vec<u8>> = None;
        if let Some(cs) = charset.as_deref().filter(|c| !c.is_empty()) {
            let csn = charset_name(cs);
            if csn.contains('\0') {
                return Err(PyErr("ValueError")); // codec-nevben NUL: "embedded null character"
            }
            if !ascii_compatible(&csn) {
                conv = Some(safe_decode(data, Some(&csn), Errors::Mixed, None).into_bytes()); // mixed: a kosza 8 bites byte-ok megmaradnak
                charset = Some("utf-8".to_string());
            }
        }
        owned = html::html2text(conv.as_deref().unwrap_or(data));
        data = &owned;
    }

    let mut charset = charset_name(charset.as_deref().filter(|c| !c.is_empty()).unwrap_or("iso8859-1"));
    let is_rtf = matches!(ctyp, "application/rtf" | "text/rtf");
    if is_rtf {
        charset = rtf::parse_rtfhead(data, Some(&charset))?;
    }
    if charset.contains('\0') {
        return Err(PyErr("ValueError"));
    }

    // szigoru utf-8 (CESU-8 surrogate-parokkal is), ha nem megy: safe_decode (latin1/2 + utf-8 keverek, ismeretlen kodlap...)
    let text = match if ascii_compatible(&charset) { codec::decode_utf8_cesu(data) } else { None } {
        Some(s) => s,
        None => safe_decode(data, Some(&charset), Errors::Mixed, mime_charset.as_deref()), // hint: a MIME kodlap (a <meta> felulirhatta)
    };

    let text = if is_rtf { rtf::rtf_to_text(&text, &rtf::rtf_hex_encoding(&charset))? } else { html::unescape(&text) };
    Ok(fix_chars(text))
}

fn re_hdr() -> &'static Regex {
    static R: OnceLock<Regex> = OnceLock::new();
    R.get_or_init(|| Regex::new(r"=\?([^?]*?)\?([qQbB])\?(.*?)\?=").unwrap())
}

enum Strip {
    Text(String),
    Enc(Vec<u8>, String),
}

/// hdrdecode4(): RFC 2047 encoded-word-ok dekodolasa (Err: a Python ValueError-t dobna - NUL a charset nevben)
pub fn hdrdecode4(h: &[u8]) -> Result<String, PyErr> {
    let s = codec::decode_utf8(h, Errors::Mixed);
    let mut strips: Vec<Strip> = Vec::new();
    let push_text = |strips: &mut Vec<Strip>, t: &str| {
        if !t.is_empty() && !t.chars().all(py_isspace) {
            strips.push(Strip::Text(t.to_string()));
        }
    };
    let mut last = 0;
    for c in re_hdr().captures_iter(&s) {
        let m = c.get(0).unwrap();
        push_text(&mut strips, &s[last..m.start()]);
        last = m.end();
        let cset = c[1].to_lowercase();
        let cset = cset.split('*').next().unwrap().to_string();
        let cfmt = c[2].to_lowercase();
        let cenc = &c[3];
        let dec = if cfmt == "q" {
            Ok(mime::a2b_qp(cenc.replace("==", "=").as_bytes(), true))
        } else {
            let mut d = cenc.as_bytes().to_vec();
            d.extend_from_slice(b"===");
            mime::a2b_base64(&d)
        };
        match dec {
            Ok(cdec) => match strips.last_mut() {
                Some(Strip::Enc(b, cs)) if *cs == cset => b.extend_from_slice(&cdec),
                _ => strips.push(Strip::Enc(cdec, cset)),
            },
            Err(_) => strips.push(Strip::Text(cenc.to_string())),
        }
    }
    push_text(&mut strips, &s[last..]);
    let mut out = String::new();
    for x in strips {
        match x {
            Strip::Text(t) => out.push_str(&t),
            Strip::Enc(b, cs) => {
                let csn = charset_name(&cs);
                if csn.contains('\0') {
                    return Err(PyErr("ValueError"));
                }
                out.push_str(&safe_decode(&b, Some(&csn), Errors::Mixed, None))
            }
        }
    }
    Ok(fix_chars(out))
}

fn re_stag() -> &'static Regex {
    static R: OnceLock<Regex> = OnceLock::new();
    R.get_or_init(|| Regex::new(r"\*\*\*\*\*SPAM[{(][0-9][.0-9]*[)}]\*\*\**").unwrap())
}

/// remove_spamtag()
pub fn remove_spamtag(text: &str) -> String {
    let mut t = re_stag().replace_all(text, "").into_owned();
    for tag in [
        "*****SPAM*****", "[SPAM]", "[Spam]", "[SpaM]", "[E:spam]", "[E:infected]", "[K:Spam]", "[K:Phishing]",
        "[K:Virus]", "[K:Mass]", "[Outlook levélszemét-bejelentő]", "[Outlook junk mail report]",
    ] {
        if t.contains(tag) {
            t = t.replace(tag, "");
        }
    }
    t
}

/// Egy level-resz utja: szintenkent (szulo tipusa, sorszam, sajat tipus)
type Path<'a> = Vec<(&'a str, usize, &'a str)>;

fn leaves<'a, 'b>(e: &'a mime::Eml<'b>, path: &Path<'a>, out: &mut Vec<(&'a mime::Eml<'b>, Path<'a>)>) {
    if e.parts.is_empty() {
        out.push((e, path.clone()));
    }
    for (i, p) in e.parts.iter().enumerate() {
        let mut path = path.clone();
        path.push((&e.ctyp, i, &p.ctyp));
        leaves(p, &path, out);
    }
}

/// eml2str.MIXED_MIN: a multipart/mixed kesobbi sima szovege legalabb ilyen hosszu legyen, hogy levaltsa az elsot
const MIXED_MIN: usize = 500;

/// mixed_siblings(): a ket levelresz egy mixed-szeru multipart kulon tagjaiban van-e (a csatolt level, message/*, nem ilyen)
fn mixed_siblings(a: &Path, b: &Path) -> bool {
    match a.iter().zip(b).find(|(x, y)| x.1 != y.1) {
        Some((_, y)) => !matches!(y.0, "multipart/alternative" | "multipart/report") && !y.2.starts_with("message/"),
        None => false,
    }
}

/// eml2str(msg, ds2=True) -> (subject, text); a subject ures, ha nincs (a Python ilyenkor csak a text-et adja vissza).
/// Err: a Python verzio ezen a levelen kivetelt dobna (a hiba Python-tipusneve).
pub fn eml2str(msg: &[u8]) -> Result<(String, String), &'static str> {
    let eml = mime::parse_eml(msg, 0, 0, msg.len()).map_err(|e| e.0)?;

    let mut subject = String::new();
    for h in &eml.headers {
        let Some(c) = h.iter().position(|&b| b == b':') else { continue };
        if h[..c].eq_ignore_ascii_case(b"subject") {
            if let Ok(s) = hdrdecode4(&h[c + 1..]) {
                subject = remove_spamtag(&s);
                // tobb Subject eseten az elso nem ures nyer; ha mind ures, marad az utolso
                if !py_strip(&subject).is_empty() {
                    break;
                }
            }
        }
    }

    let mut parts = Vec::new();
    leaves(&eml, &Vec::new(), &mut parts);
    let mut text = String::new();
    let mut tpath: Path = Vec::new(); // a text-et ado resz utvonala
    let mut thtml = false; // es html-e
    let mut attach = Vec::new(); // a csatolt szoveges reszek
    for (p, path) in parts {
        let mut ctyp = p.fixed_type();
        let attached = p.disp.as_deref() == Some("attachment");
        let is_text = ctyp.split('/').next() == Some("text");
        // az atirt tipusu (.doc) RTF csatolmany nem: tobbnyire kartevo, a csali szovege kiszoritana a levelet
        if (is_text && !attached)
            || matches!(ctyp.as_str(), "application/ics" | "application/ms-tnef")
            || (ctyp == "application/rtf" && (p.ctyp == ctyp || !attached))
        {
            let Some(payload) = p.text_payload(&mut ctyp) else { continue };
            if ctyp == "application/pdf" {
                continue; // a base64 alatt PDF / RTF is lehetett
            }
            let data = decode_payload(&payload, &ctyp, p.charset.as_deref()).map_err(|e| e.0)?;
            let html = matches!(ctyp.as_str(), "text/html" | "application/ms-tnef");
            let has_text = !py_strip(&text).is_empty();
            let better = if has_text && (thtml || !html) && (matches!(ctyp.as_str(), "text/calendar" | "application/ics") || mixed_siblings(&tpath, &path)) {
                let n = py_len(py_strip(&data));
                n >= 2 * py_len(py_strip(&text)) && (html || n >= MIXED_MIN)
            } else {
                let dlen = py_len(&data);
                // a betu es szam nelkuli (csak &nbsp;, kep) HTML ne irja felul a jo szoveget
                (text.is_empty() || (html && dlen > 20) || dlen > py_len(&text) / 2) && !(html && has_text && !data.chars().any(codec::py_isalnum))
            };
            if better || text.starts_with("Spam detection software,") {
                text = data;
                tpath = path;
                thtml = html;
            }
            if html && py_len(&text) > 200 {
                break;
            }
        } else if ctyp.starts_with("text/") {
            attach.push((p, ctyp));
        }
    }
    // a levelnek nincs szovege: az elso (nem ures) szoveges csatolmany az
    for (p, mut ctyp) in attach {
        if !py_strip(&text).is_empty() {
            break;
        }
        if let Some(d) = p.text_payload(&mut ctyp) {
            if ctyp.starts_with("text/") {
                text = decode_payload(&d, &ctyp, p.charset.as_deref()).map_err(|e| e.0)?;
            }
        }
    }
    Ok((subject, text))
}
