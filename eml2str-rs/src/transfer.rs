//! Tartalom-felismeres: jeloletlen / tobbszorosen alkalmazott base64 es quoted-printable feloldasa (undo_transfer,
//! qp_detect, qp_decode), valamint a tartalom eleje alapjan a PDF / RTF tipus (fix_type) - az eml2str.py azonos nevu
//! fuggvenyei. A szabalyok indoklasa ott van; itt a regexeknek megfelelo kezi keresok allnak.

use crate::mime::a2b_base64;
use crate::util::*;
use regex::bytes::Regex;
use std::sync::OnceLock;

#[inline]
pub(crate) fn is_b64(b: u8) -> bool {
    b.is_ascii_alphanumeric() || b == b'+' || b == b'/'
}

/// [0-9A-F]: a QP-kodolok nagybetus hexat irnak
#[inline]
fn is_hex(b: u8) -> bool {
    matches!(b, b'0'..=b'9' | b'A'..=b'F')
}

/// NOT_TEXT_RE.search(): dekodolt szovegben a vezerlokarakterek kozul csak TAB, LF, CR lehet
pub(crate) fn not_text(d: &[u8]) -> bool {
    d.iter().any(|&b| b < 32 && !matches!(b, 9 | 10 | 13))
}

fn skip_ws(d: &[u8]) -> &[u8] {
    &d[d.iter().take_while(|&&b| is_bws(b)).count()..]
}

/// PDF_RE.match()
pub(crate) fn is_pdf(d: &[u8]) -> bool {
    let d = skip_ws(d);
    d.starts_with(b"%PDF-") && d.get(5).is_some_and(|b| b.is_ascii_digit())
}

/// fix_type(): a biztosan felismerheto PDF es RTF tipusa, minden mas tipus marad (None). b64: a data meg base64 kodolt
pub(crate) fn detect_type(d: &[u8], b64: bool) -> Option<&'static str> {
    let s = skip_ws(d);
    let (pdf, rtf) = if b64 {
        (s.starts_with(b"JVBERi0"), s.starts_with(b"e1xydG") && s.get(6).is_some_and(|b| (b'Y'..=b'b').contains(b)))
    } else {
        (is_pdf(s), s.starts_with(b"{\\rtf"))
    };
    if pdf {
        Some("application/pdf")
    } else if rtf {
        Some("application/rtf")
    } else {
        None
    }
}

/// QP_URLPRE_RE.search(data, max(0, p-69), p): kozvetlenul a p-n allo = jel elott URL-parameter neve all-e.
/// limit: a nev legnagyobb hossza (a qp_decode-ban nincs korlat)
fn url_param_before(data: &[u8], p: usize, limit: usize) -> bool {
    let name = |b: u8| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'.' | b'%' | b'[' | b']' | b'-');
    let n = data[..p].iter().rev().take(limit.saturating_add(1)).take_while(|&&b| name(b)).count();
    if n == 0 || n > limit {
        return false;
    }
    let before = &data[..p - n];
    matches!(before.last(), Some(b'?' | b'&')) || before.ends_with(b"&amp;")
}

/// a soremeles hossza d elejen (\r?\n), 0: nincs
fn newline_len(d: &[u8]) -> usize {
    if d.first() == Some(&b'\n') {
        1
    } else if d.starts_with(b"\r\n") {
        2
    } else {
        0
    }
}

fn eqs(data: &[u8]) -> impl Iterator<Item = usize> + '_ {
    memchr::memchr_iter(b'=', data)
}

/// =80..=FF kod all-e i-n
fn is_hi(data: &[u8], i: usize) -> bool {
    data.get(i) == Some(&b'=') && matches!(data.get(i + 1), Some(b'8' | b'9' | b'A'..=b'F')) && data.get(i + 2).is_some_and(|&b| is_hex(b))
}

/// QP_RUN_RE talalatai kozul az ervenyes UTF-8 kodsorok szama (egymast koveto, legalabb ket 8 bites kod)
fn utf8_runs(data: &[u8]) -> usize {
    let hv = |b: u8| (b as char).to_digit(16).unwrap() as u8;
    let (mut n, mut end) = (0, 0);
    let mut run = Vec::new();
    for e in eqs(data) {
        if e < end {
            continue;
        }
        run.clear();
        let mut i = e;
        while is_hi(data, i) {
            run.push((hv(data[i + 1]) << 4) | hv(data[i + 2]));
            i += 3;
        }
        end = i;
        if run.len() >= 2 && std::str::from_utf8(&run).is_ok() {
            n += 1;
        }
    }
    n
}

/// qp_count(data, QP_HIW_RE, 1): ekezetes betu kodja szo belsejeben ([A-Za-z]=[C-F][0-9A-F][a-z], egymast nem atfedo talalatok)
fn word_codes(data: &[u8]) -> usize {
    let (mut n, mut end) = (0, 0);
    for e in eqs(data) {
        if e > end
            && data[e - 1].is_ascii_alphabetic()
            && matches!(data.get(e + 1), Some(b'C'..=b'F'))
            && data.get(e + 2).is_some_and(|&b| is_hex(b))
            && data.get(e + 3).is_some_and(|b| b.is_ascii_lowercase())
        {
            end = e + 4;
            if !url_param_before(data, e, 64) {
                n += 1;
            }
        }
    }
    n
}

/// QP_BAD_RE.search(): ervenytelen = jel (kisbetus hexa is), vagy vezerlokarakter kodja
fn has_bad_code(data: &[u8]) -> bool {
    eqs(data).any(|e| {
        let d = &data[e + 1..];
        match (d.first(), d.get(1)) {
            (Some(&a), Some(&b)) if is_hex(a) && is_hex(b) => (a == b'0' && !matches!(b, b'9' | b'A' | b'D')) || a == b'1' || (a == b'7' && b == b'F'),
            _ => newline_len(d) == 0,
        }
    })
}

/// beagyazott nyers level (pl. visszapattano): csak egy resze QP
fn re_raw_mail() -> &'static Regex {
    static R: OnceLock<Regex> = OnceLock::new();
    R.get_or_init(|| Regex::new(r"(?-u)=\?[\w-]+\?[bqBQ]\?|\nReceived: |\nReturn-Path: ").unwrap())
}

/// qp_detect(): be nem jelentett quoted-printable-e
pub fn qp_detect(data: &[u8], ctyp: &str) -> bool {
    if matches!(ctyp, "text/calendar" | "application/ics") {
        return false;
    }
    // QP_SCAN_RE: =3D, =80..=FF, es a lagy sortores, ami utan van folytatosor (es nem ==\n)
    let (mut n3, mut nsoft, mut nhi) = (0usize, 0usize, 0usize);
    for e in eqs(data) {
        if data[e + 1..].starts_with(b"3D") {
            n3 += 1;
        } else if is_hi(data, e) {
            nhi += 1;
        } else {
            let nl = newline_len(&data[e + 1..]);
            if nl > 0 && !(e > 0 && data[e - 1] == b'=') && data.get(e + 1 + nl).is_some_and(|b| !matches!(b, b'\r' | b'\n')) {
                nsoft += 1;
            }
        }
    }
    if n3 + nsoft + nhi < 2 {
        return false;
    }
    let mut sure = n3 >= 3 && eqs(data).filter(|&e| data[e + 1..].starts_with(b"3D") && !url_param_before(data, e, 64)).take(3).count() == 3;
    if !sure && nhi >= 6 {
        sure = utf8_runs(data) >= 3;
    }
    let mut strong = sure;
    if !strong && nhi >= 3 {
        let n = word_codes(data);
        strong = n >= 3 && n * 50 >= eqs(data).count();
    }
    if strong && !re_raw_mail().is_match(data) {
        return true;
    }
    if !sure && nsoft < 2 && (nhi < 3 || eqs(data).filter(|&e| is_hi(data, e) && !url_param_before(data, e, 64)).take(3).count() < 3) {
        return false;
    }
    data.is_ascii() && !has_bad_code(data)
}

/// qp_decode(): csak azt a kodot oldja fel, ami QP-kodolotol szarmazhat, a kevert reszek nyers darabjaihoz nem nyul
pub fn qp_decode(data: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(data.len());
    let mut last = 0;
    for e in eqs(data) {
        let d = &data[e + 1..];
        let nl = newline_len(d);
        if nl > 0 {
            if e > 0 && data[e - 1] == b'=' {
                continue;
            }
            out.extend_from_slice(&data[last..e]);
            last = e + 1 + nl;
        } else if d.len() >= 2 && is_hex(d[0]) && is_hex(d[1]) {
            let hv = |b: u8| (b as char).to_digit(16).unwrap() as u8;
            let v = (hv(d[0]) << 4) | hv(d[1]);
            if (v < 32 && !matches!(v, 9 | 10 | 13)) || v == 127 || v.is_ascii_alphanumeric() || (v != b'=' && url_param_before(data, e, usize::MAX)) {
                continue;
            }
            out.extend_from_slice(&data[last..e]);
            out.push(v);
            last = e + 3;
        }
    }
    out.extend_from_slice(&data[last..]);
    out
}

/// B64_START_RE.match()
fn b64_start(data: &[u8]) -> bool {
    let d = skip_ws(data);
    let n = d.iter().take_while(|&&b| is_b64(b)).count();
    if n < 24 {
        return false;
    }
    let mut d = &d[n..];
    for _ in 0..2 {
        d = d.strip_prefix(b"=").unwrap_or(d);
    }
    match d {
        [] => true,
        [b'!', b, ..] => is_bws(*b),
        [b, ..] => is_bws(*b),
    }
}

/// B64_BREAK_RE.sub(b'', data): a regi sendmail tordelese ("!", sorveg, szokoz)
fn drop_b64_breaks(data: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(data.len());
    let mut last = 0;
    for e in memchr::memchr_iter(b'!', data) {
        let nl = newline_len(&data[e + 1..]);
        if nl > 0 && matches!(data.get(e + 1 + nl), Some(b' ' | b'\t')) {
            out.extend_from_slice(&data[last..e]);
            last = e + nl + 2;
        }
    }
    out.extend_from_slice(&data[last..]);
    out
}

/// undo_transfer(): a (tobbszorosen is) kodolt szoveg feloldva; None: nem volt mit feloldani
pub fn undo_transfer(data: &[u8], ctyp: &str) -> Option<Vec<u8>> {
    let mut res: Option<Vec<u8>> = None;
    for _ in 0..3 {
        let cur: &[u8] = res.as_deref().unwrap_or(data);
        let d = if b64_start(cur) {
            let joined = drop_b64_breaks(cur);
            let lines: Vec<&[u8]> = joined.split(|&b| is_bws(b)).filter(|l| !l.is_empty()).collect();
            let mut s = lines.concat();
            while s.last() == Some(&b'=') {
                s.pop();
            }
            if s.len() % 4 == 1 || !s.iter().all(|&b| is_b64(b)) {
                break;
            }
            let sure = lines.len() > 1
                && lines[0].len() >= 40
                && lines[..lines.len() - 1].iter().all(|l| l.len() == lines[0].len())
                && !s.iter().all(|b| b.is_ascii_hexdigit());
            s.extend_from_slice(b"==");
            let Ok(mut d) = a2b_base64(&s) else { break };
            let keep = d.iter().rposition(|&b| b != 0).map_or(0, |i| i + 1);
            if not_text(&d[..keep]) {
                return if sure || is_pdf(&d) { Some(d) } else { res };
            }
            d.truncate(keep);
            // 8 bites kodlap: legalabb 3/4 resze ascii legyen
            if !sure && std::str::from_utf8(&d).is_err() && d.iter().filter(|&&b| (32..127).contains(&b) || is_bws(b)).count() * 4 < d.len() * 3 {
                break;
            }
            d
        } else if qp_detect(cur, ctyp) {
            let d = qp_decode(cur);
            if d == cur {
                break;
            }
            d
        } else {
            break;
        };
        res = Some(d);
    }
    res
}
