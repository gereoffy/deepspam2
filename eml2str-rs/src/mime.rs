//! MIME: parse_eml, parse_ctyp, decode_body, text_payload + a binascii a2b_base64 / a2b_qp pontos megfeleloje
//! (a Python MIME-hibalistaja, a _mime_errors, nincs portolva: az eml2str() kimenetere nem hat)

use crate::rtf::PyErr;
use crate::transfer::{detect_type, is_b64, not_text, undo_transfer};
use crate::util::*;

/// binascii.a2b_base64 (CPython 3.9, nem-strict): az ervenytelen karaktereket atugorja, az elso ervenyes
/// padding-sorozat (quad_pos >= 2 utan) lezarja a dekodolast; ha a vegen quad_pos != 0 -> binascii.Error
pub fn a2b_base64(data: &[u8]) -> Result<Vec<u8>, ()> {
    let mut out = Vec::with_capacity(data.len() / 4 * 3 + 3);
    let mut quad_pos = 0;
    let mut leftchar: u32 = 0;
    let mut pads = 0;
    for &c in data {
        if c == b'=' {
            if quad_pos >= 2 {
                pads += 1;
                if quad_pos + pads >= 4 {
                    return Ok(out);
                }
            }
            continue;
        }
        let v = match c {
            b'A'..=b'Z' => c - b'A',
            b'a'..=b'z' => c - b'a' + 26,
            b'0'..=b'9' => c - b'0' + 52,
            b'+' => 62,
            b'/' => 63,
            _ => continue,
        } as u32;
        pads = 0;
        match quad_pos {
            0 => {
                quad_pos = 1;
                leftchar = v;
            }
            1 => {
                quad_pos = 2;
                out.push(((leftchar << 2) | (v >> 4)) as u8);
                leftchar = v & 0x0f;
            }
            2 => {
                quad_pos = 3;
                out.push(((leftchar << 4) | (v >> 2)) as u8);
                leftchar = v & 0x03;
            }
            _ => {
                quad_pos = 0;
                out.push(((leftchar << 6) | v) as u8);
                leftchar = 0;
            }
        }
    }
    if quad_pos != 0 {
        return Err(());
    }
    Ok(out)
}

/// binascii.a2b_qp(data, header)
pub fn a2b_qp(data: &[u8], header: bool) -> Vec<u8> {
    let n = data.len();
    let mut out = Vec::with_capacity(n);
    let mut i = 0;
    while i < n {
        let c = data[i];
        if c == b'=' {
            i += 1;
            if i >= n {
                break;
            }
            if data[i] == b'\n' || data[i] == b'\r' {
                if data[i] != b'\n' {
                    while i < n && data[i] != b'\n' {
                        i += 1;
                    }
                }
                if i < n {
                    i += 1;
                }
            } else if data[i] == b'=' {
                out.push(b'=');
                i += 1;
            } else if i + 1 < n && data[i].is_ascii_hexdigit() && data[i + 1].is_ascii_hexdigit() {
                let h = |b: u8| (b as char).to_digit(16).unwrap() as u8;
                out.push((h(data[i]) << 4) | h(data[i + 1]));
                i += 2;
            } else {
                out.push(b'=');
            }
        } else if header && c == b'_' {
            out.push(b' ');
            i += 1;
        } else {
            out.push(c);
            i += 1;
        }
    }
    out
}

/// decode_b64(): ha a lezaras (=) utan is van adat, a = jeleket kihagyva, egyben dekodolja (mint az Outlook); az
/// egyetlen folos karaktert a vegen elhagyja
fn decode_b64(data: &[u8]) -> Result<Vec<u8>, ()> {
    let more = find(data, b"=", 0).is_some_and(|q| data[q..].iter().any(|&b| is_b64(b)));
    let mut d = Vec::with_capacity(data.len() + 3);
    if more {
        d.extend(data.iter().copied().filter(|&b| b != b'='));
    } else {
        d.extend_from_slice(data);
    }
    let n = d.len();
    d.extend_from_slice(b"===");
    a2b_base64(&d).or_else(|_| {
        d.truncate(n);
        d.retain(|&b| is_b64(b));
        d.pop();
        d.extend_from_slice(b"===");
        a2b_base64(&d)
    })
}

/// decode_body()
fn decode_body(data: &[u8], encoding: &str) -> Vec<u8> {
    if encoding == "base64" {
        if let Ok(v) = decode_b64(data) {
            return v;
        }
    } else if encoding == "quoted-printable" {
        // data.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
        let mut d = Vec::with_capacity(data.len() + data.len() / 32);
        let mut i = 0;
        while i < data.len() {
            if data[i] == b'\r' && i + 1 < data.len() && data[i + 1] == b'\n' {
                i += 1;
                continue;
            }
            if data[i] == b'\n' {
                d.extend_from_slice(b"\r\n");
            } else {
                d.push(data[i]);
            }
            i += 1;
        }
        return a2b_qp(&d, false);
    }
    data.to_vec()
}

/// a parse_ctyp() altal kitoltott dict (beszurasi sorrendben, a kesobbi azonos kulcs felulirja az erteket)
#[derive(Default)]
pub struct Ct(Vec<(Vec<u8>, Vec<u8>)>);
impl Ct {
    fn set(&mut self, k: Vec<u8>, v: Vec<u8>) {
        match self.0.iter_mut().find(|(kk, _)| *kk == k) {
            Some(e) => e.1 = v,
            None => self.0.push((k, v)),
        }
    }
    pub fn get(&self, k: &[u8]) -> Option<&[u8]> {
        self.0.iter().find(|(kk, _)| kk == k).map(|(_, v)| v.as_slice())
    }
    fn has_name(&self) -> bool {
        self.0.iter().any(|(k, _)| k.starts_with(b"name") || k.starts_with(b"filename"))
    }
}

/// parse_ctyp(): "Content-*: value; name=value; ..." -> ct
fn parse_ctyp(data: &[u8], hdr: &[u8], ct: &mut Ct) {
    let mut p = find(data, b";", 0).unwrap_or(data.len());
    let start = data[..p].iter().position(|&b| !is_bws(b)).unwrap_or(p);
    let end = data[start..p].iter().position(|&b| is_bws(b)).map_or(p, |i| start + i);
    let mut v = &data[start..end]; // idezojeles tipus: "text/html"
    while let [b'"' | b'\'', rest @ ..] = v {
        v = rest;
    }
    while let [rest @ .., b'"' | b'\''] = v {
        v = rest;
    }
    ct.set(hdr.to_vec(), v.to_vec());
    if data[end..p].contains(&b'=') {
        p = end; // hianyzo pontosvesszo a tipus utan: multipart/mixed boundary="x"
    }

    let mut q = p + 1;
    let mut ijel = 0u8;
    let mut eqsn = false;
    let mut name: Vec<u8> = Vec::new();
    let mut value: Vec<u8> = Vec::new();
    while q < data.len() {
        let c = data[q];
        q += 1;
        if ijel != 0 {
            if c == b'\\' && q < data.len() {
                value.push(data[q]);
                q += 1;
            } else if c == ijel {
                ijel = 0;
            } else {
                value.push(c);
            }
        } else if c == 59 {
            if !name.is_empty() {
                ct.set(blower(&name), brstrip(&value).to_vec());
            }
            name.clear();
            value.clear();
            eqsn = false;
        } else if eqsn {
            if c == 34 || (c == 39 && value.is_empty() && !name.is_empty() && *name.last().unwrap() != 42) {
                ijel = c;
            } else if !value.is_empty() || c > 32 {
                value.push(c);
            }
        } else if c == 61 {
            while name.last().is_some_and(|&b| b <= 32) {
                name.pop();
            }
            eqsn = true;
        } else if !name.is_empty() || c > 32 {
            name.push(c);
        }
    }
    if !name.is_empty() {
        ct.set(blower(&name), brstrip(&value).to_vec());
    }
}

pub struct Eml<'a> {
    pub headers: Vec<Vec<u8>>,
    pub ctyp: String,
    pub charset: Option<String>,
    pub disp: Option<String>,
    /// a teljes level, es benne a nyers (Content-Transfer-Encoding szerint meg nem dekodolt) torzs helye; None: multipart
    data: &'a [u8],
    body: Option<(usize, usize)>,
    cenc: String,
    pub parts: Vec<Eml<'a>>,
}

impl Eml<'_> {
    /// get_payload(): a dekodolt torzs. Csak a ténylegesen hasznalt reszekre fut le (parse_eml(decode='lazy')).
    pub fn payload(&self) -> Option<Vec<u8>> {
        self.body.map(|(a, b)| decode_body(&self.data[a..b.max(a)], &self.cenc))
    }

    /// fix_type() a meg nem dekodolt torzson: a tipus, amit a tartalom eleje mutat, kulonben a megadott
    pub fn fixed_type(&self) -> String {
        self.body
            .and_then(|(a, _)| detect_type(&self.data[a..], self.cenc == "base64"))
            .map_or_else(|| self.ctyp.clone(), str::to_string)
    }

    /// text_payload(): mint a payload(), de a text/* reszeknel a jeloletlen base64 / QP kodolast is feloldja, es a tipust (ctyp:
    /// a fixed_type() erteke) is javitja. None: nincs torzs, vagy a szovegnek jelolt resz base64 kodolt binaris adat
    pub fn text_payload(&self, ctyp: &mut String) -> Option<Vec<u8>> {
        let fix = |d: &[u8], ctyp: &mut String| {
            if let Some(t) = detect_type(d, false) {
                *ctyp = t.to_string();
            }
        };
        let mut data = self.payload()?;
        fix(&data, ctyp);
        if data.is_empty() || !ctyp.starts_with("text/") {
            return Some(data);
        }
        if self.cenc == "quoted-printable" {
            data = fix_wide_qp(data);
        }
        if let Some(d) = undo_transfer(&data, ctyp) {
            let binary = not_text(&d) && !not_text(&data); // a feloldas hozta be a vezerlokaraktert
            fix(&d, ctyp);
            if binary && ctyp.starts_with("text/") {
                return None;
            }
            return Some(d);
        }
        Some(data)
    }
}

/// QP_WIDE_RE: hibas QP, a 255 feletti unicode kod 3 jegyu lett: =151 (U+0151) -> \x15 es "1"
fn fix_wide_qp(data: Vec<u8>) -> Vec<u8> {
    let hit = |i: usize| (0x10..0x18).contains(&data[i]) && matches!(data.get(i + 1), Some(b'0'..=b'9' | b'A'..=b'F'));
    if !(0..data.len()).any(hit) {
        return data;
    }
    let mut out = Vec::with_capacity(data.len() + 16);
    let mut i = 0;
    while i < data.len() {
        if hit(i) {
            let c = ((data[i] as u32) << 4) | (data[i + 1] as char).to_digit(16).unwrap();
            out.extend_from_slice(char::from_u32(c).unwrap().encode_utf8(&mut [0; 4]).as_bytes());
            i += 2;
        } else {
            out.push(data[i]);
            i += 1;
        }
    }
    out
}

/// .decode("us-ascii", errors="ignore").lower()
fn ascii_lower(b: &[u8]) -> String {
    b.iter().filter(|c| c.is_ascii()).map(|c| c.to_ascii_lowercase() as char).collect()
}

/// A fejlecvege abszolut pozicioja az elso ures sor utan, kulonben pend - egyetlen menetben, mint a Pythonban.
fn header_end(data: &[u8], p0: usize, pend: usize) -> usize {
    let d = &data[..pend];
    for i in memchr::memchr_iter(b'\n', &d[p0..]).map(|i| i + p0) {
        if i == p0 || (i == p0 + 1 && d[p0] == b'\r') {
            return i + 1; // ures fejlec: az elso sor mar az elvalaszto
        }
        if i + 1 < pend && d[i + 1] == b'\n' {
            return i + 2;
        }
        if i > p0 && d[i - 1] == b'\r' && i + 2 < pend && d[i + 1] == b'\r' && d[i + 2] == b'\n' {
            return i + 3;
        }
    }
    pend
}

/// Fejlec-sor kezdodik-e d elejen: `[A-Za-z][-.\w]*[ \t]*:(?!//)` -> a ':' utani pozicio. dot: a nevben '.' is lehet
fn header_name(d: &[u8], dot: bool) -> Option<usize> {
    if !d.first()?.is_ascii_alphabetic() {
        return None;
    }
    let mut i = d.iter().take_while(|&&b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_' || (dot && b == b'.')).count();
    i += d[i..].iter().take_while(|&&b| b == b' ' || b == b'\t').count();
    (d.get(i) == Some(&b':') && !d[i + 1..].starts_with(b"//")).then_some(i + 1)
}

/// a sorok kezdopozicioi data[p..end]-ben (p maga csak akkor, ha sor elejen all): a regexek `^` jele MULTILINE modban
fn line_starts(data: &[u8], p: usize, end: usize) -> impl Iterator<Item = usize> + '_ {
    let first = (p < end && (p == 0 || data[p - 1] == b'\n')).then_some(p);
    first.into_iter().chain(memchr::memchr_iter(b'\n', &data[p.min(end)..end]).map(move |i| p + i + 1))
}

/// PART_HDRS_RE.match(data, p, end): az osszefuggo fejlec-sorok (folytatosorokkal) vege
fn header_lines_end(data: &[u8], p: usize, end: usize) -> Option<usize> {
    let d = &data[..end];
    let line_end = |i: usize| find(d, b"\n", i).map_or(end, |n| n + 1);
    let mut pos = p;
    while let Some(n) = header_name(&d[pos..], true) {
        pos = line_end(pos + n);
        loop {
            let ws = d[pos..].iter().take_while(|&&b| b == b' ' || b == b'\t').count();
            if ws == 0 || !d.get(pos + ws).is_some_and(|&b| !is_bws(b)) {
                break;
            }
            pos = line_end(pos + ws);
        }
    }
    (pos > p).then_some(pos)
}

/// CT_LINE_RE.search(data, p, end): van-e benne Content-Type fejlec-sor
fn has_ct_line(data: &[u8], p: usize, end: usize) -> bool {
    line_starts(data, p, end).any(|i| {
        let d = &data[i..end];
        d.len() > 12 && d[..12].eq_ignore_ascii_case(b"content-type") && d[12..].iter().find(|&&b| b != b' ' && b != b'\t') == Some(&b':')
    })
}

/// GUESS_BO_RE.search(data, p, end): a torzs elso olyan "--xxx" sora, amit rogton Content-* fejlec kovet -> (a sor elotti \n helye, xxx)
fn guess_boundary(data: &[u8], p: usize, end: usize) -> Option<(usize, &[u8])> {
    let d = &data[..end];
    let mut i = p;
    while let Some(x) = find(d, b"\n--", i) {
        i = x + 1;
        let l = x + 3;
        let Some(e) = memchr::memchr2(b'\r', b'\n', &d[l..]).map(|k| l + k) else { return None };
        let next = if d[e] == b'\n' { e + 1 } else if d.get(e + 1) == Some(&b'\n') { e + 2 } else { continue };
        if e == l || !d.get(next..next + 8).is_some_and(|h| h.eq_ignore_ascii_case(b"content-")) {
            continue;
        }
        let trail = d[l..e].iter().rev().take_while(|&&b| b == b' ' || b == b'\t').count();
        let n = (e - l - trail).max(1);
        if n <= 200 {
            return Some((x, &d[l..l + n]));
        }
    }
    None
}

/// a MIME-fa legnagyobb melysege (eml2str.MAX_MIME_DEPTH): ennel melyebben a multipart / message reszeket nem bontjuk tovabb
const MAX_DEPTH: usize = 10;

/// parse_eml(data, decode='lazy', level, p, pend)
pub fn parse_eml(data: &[u8], level: usize, p0: usize, pend: usize) -> Result<Eml<'_>, PyErr> {
    let mut hsize = header_end(data, p0, pend);

    // nincs ures sor a resz fejlece utan: a torzs ott kezdodik, ahol a fejlec-sorok elfogynak. Ha kesobb, mar a szovegben
    // van ures sor, akkor csak ha addig nem jon tobb fejlec
    if level > 0 {
        if let Some(e) = header_lines_end(data, p0, hsize) {
            if !bstrip(&data[e..hsize]).is_empty() && (hsize == pend || !line_starts(data, e, hsize).any(|i| header_name(&data[i..hsize], true).is_some())) {
                hsize = e;
            }
        }
    }

    // a fejlecet egy ures sor kettevagta: Content-Type csak a kovetkezo bekezdesben van
    if hsize < pend && !has_ct_line(data, p0, hsize) {
        let mut q = header_end(data, hsize, pend);
        if let Some(b) = find(&data[..q], b"\n--", hsize.saturating_sub(1)) {
            q = b + 1; // a boundary mar nem a fejlec resze
        }
        if has_ct_line(data, hsize, q) {
            hsize = q;
        }
    }

    let mut headers: Vec<Vec<u8>> = Vec::new();
    let mut hdr: Option<Vec<u8>> = None;
    let hpart = if p0 <= hsize { &data[p0..hsize] } else { &b""[..] };
    for rawline in hpart.split(|&b| b == b'\n') {
        let mut line = rawline;
        while let [rest @ .., b'\r'] = line {
            line = rest;
        }
        if !line.is_empty() && (line[0] == 9 || line[0] == 32) {
            let Some(h) = hdr.as_mut() else { continue }; // arva folytatosor
            let mut k = 0;
            while k < line.len() && (line[k] == b'\t' || line[k] == b' ') {
                k += 1;
            }
            h.push(b' ');
            h.extend_from_slice(&line[k..]);
            continue;
        }
        if let Some(h) = hdr.take() {
            if !h.is_empty() {
                headers.push(h);
            }
        }
        hdr = Some(line.to_vec());
    }
    if let Some(h) = hdr {
        if !h.is_empty() {
            headers.push(h);
        }
    }

    // fejlec es ures sor nelkul, rogton szoveggel kezdodo MIME resz: egyik "fejlec" sem az, igy az egesz resz szoveg
    if level > 0 && !bstrip(&data[p0..hsize]).is_empty() && !headers.iter().any(|h| header_name(h, false).is_some()) {
        headers.clear();
        hsize = p0;
    }

    let mut ct = Ct::default();
    for h in &headers {
        let Some(c) = h.iter().position(|&b| b == b':') else { continue };
        let name = &h[..c];
        let key: &[u8] = match blower(name).as_slice() {
            b"content-type" => b"_ct",
            b"content-disposition" => b"_cd",
            b"content-transfer-encoding" => b"_ce",
            _ => continue,
        };
        let had_b64 = key == b"_ce" && ct.get(b"_ce") == Some(b"base64");
        parse_ctyp(&h[c + 1..], key, &mut ct);
        if key == b"_ce" {
            // tobb kozul a base64 nyer; a "base-64" is az
            let mut ce = blower(ct.get(b"_ce").unwrap_or(b""));
            ce.retain(|&b| b != b'-');
            if had_b64 || ce == b"base64" {
                ct.set(b"_ce".to_vec(), b"base64".to_vec());
            }
        }
    }

    let mut ctyp = ascii_lower(ct.get(b"_ct").unwrap_or(b""));
    let mut guess = None;
    if ctyp.is_empty() || (ctyp.starts_with("multipart/") && ct.get(b"boundary").unwrap_or(b"").is_empty()) {
        guess = guess_boundary(data, hsize.saturating_sub(1), pend);
    }
    // nincs Content-Type, de a torzs boundary-kkel tagolt. Ha elotte is van Content-Type sor, az szovegkent idezett level
    if let (Some((x, _)), true) = (guess, ctyp.is_empty()) {
        if has_ct_line(data, hsize, x + 1) {
            guess = None;
        } else {
            ctyp = "multipart/mixed".to_string();
        }
    }
    let mut cenc = ascii_lower(ct.get(b"_ce").unwrap_or(b""));
    // base64-nek jelolt, de sima szoveg / html (csak a nev nelkuli, nem csatolt szovegnel)
    if cenc == "base64"
        && ctyp.starts_with("text/")
        && !ct.has_name()
        && !ct.get(b"_cd").unwrap_or(b"").eq_ignore_ascii_case(b"attachment")
        && data[hsize..pend.min(hsize + 200).max(hsize)].iter().any(|&b| !(is_b64(b) || b == b'=' || b == b'!' || is_bws(b)))
    {
        cenc.clear();
    }
    let disp = ct.get(b"_cd").map(ascii_lower);
    let cset = ct.get(b"charset").map(ascii_lower);
    let mut eml = Eml {
        headers,
        ctyp: if ctyp.is_empty() { "text/plain".to_string() } else { ctyp.clone() },
        charset: cset,
        disp,
        data,
        body: None,
        cenc: String::new(),
        parts: Vec::new(),
    };

    let boundary = ct.get(b"boundary");
    if level < MAX_DEPTH && (guess.is_some() || boundary.is_some()) && ctyp.starts_with("multipart/") {
        let mut bo = b"--".to_vec();
        bo.extend_from_slice(guess.map_or_else(|| boundary.unwrap_or(b""), |g| g.1));
        let mut q = hsize;
        let mut p = hsize;
        let mut first = true;
        let mut last = false; // volt mar zaro boundary
        while p < pend {
            let pp;
            match find(&data[..pend], &bo, p) {
                None => {
                    if first && guess.is_none() {
                        // a megadott boundary sehol nincs: hatha mas van helyette
                        guess = guess_boundary(data, hsize.saturating_sub(1), pend);
                        if let Some((_, g)) = guess {
                            bo.truncate(2);
                            bo.extend_from_slice(g);
                            p = q;
                            continue;
                        }
                    }
                    p = pend;
                    pp = pend;
                    if last {
                        // kobor masodik zarosor: egyetlen, szokoz nelkuli "--" kezdetu sor a zaro boundary utan
                        let s = bstrip(&data[q.min(pend)..pend]);
                        if s.starts_with(b"--") && !s.iter().any(|&b| is_bws(b)) {
                            q = pend;
                        }
                    }
                }
                Some(x) => {
                    let mut x2 = x;
                    p = x + bo.len();
                    if x2 > 0 && data[x2 - 1] == 10 {
                        x2 -= 1;
                        if x2 > 0 && data[x2 - 1] == 13 {
                            x2 -= 1;
                        }
                    }
                    pp = x2;
                }
            }
            if data.get(p..p + 2) == Some(b"--") {
                p += 2;
                last = true;
            }
            if p >= pend || data[p] <= 32 || data.get(p..p + 8) == Some(b"Content-") {
                let part: &[u8] = if q < pp { &data[q..pp] } else { b"" };
                if !part.is_empty() && bstrip(part).len() > 2 {
                    if first && contains(part, b"Content-Type:") {
                        q += find(part, b"Content-", 0).unwrap();
                        first = false;
                    }
                    if !first
                        || part.len() >= 300
                        || !(contains(part, b"MIME") || contains(&blower(part), b"multipart message") || contains(&blower(part), b" mime format"))
                    {
                        eml.parts.push(parse_eml(data, level + 1, q, pp)?);
                    }
                }
                while p < pend && data[p] <= 32 && data[p] != 10 {
                    p += 1;
                }
                if p < pend && data[p] == 10 {
                    p += 1;
                }
                q = p;
                first = false;
            }
        }
    } else if level < MAX_DEPTH && ctyp.starts_with("message/") && !matches!(cenc.as_str(), "base64" | "quoted-printable") {
        eml.parts.push(parse_eml(data, level + 1, hsize, pend)?);
    } else {
        eml.body = Some((hsize, pend));
        eml.cenc = cenc;
    }
    Ok(eml)
}
