//! TNEF (winmail.dat) torzs-kinyero: a tnef_mini.py parse_tnef_body() portja, csak az eml2str() altal hasznalt mezokkel
//! (html es rtf torzs, kodlap). A sima szoveges torzset es a csatolmanyokat az eml2str() nem hasznalja, azok kimaradnak.
//! A tnef_mini.py a tnefparse (LGPL-3.0) es a compressed_rtf (MIT License, Copyright (c) 2016 Dmitry Alimov) alapjan keszult.

use crate::codec::{decode_name, decode_utf8, lookup, Errors};

#[derive(Default)]
pub struct Tnef {
    pub htmlbody: Option<String>,
    pub rtfbody: Option<Vec<u8>>,
    /// az uzenet internet codepage-e Python kodlapnevkent
    pub codepage: Option<String>,
}

const ATT_OEM_CODEPAGE: u16 = 0x9007;
const ATT_MAPI_PROPS: u16 = 0x9003;
const LVL_MESSAGE: u8 = 1;
/// ekkora attributum checksumjat akkor is megnezzuk, ha utana nem ertelmes fejlec jon
const RESYNC_SMALL: usize = 65536;

fn u16_at(d: &[u8], p: usize) -> Option<u16> {
    Some(u16::from_le_bytes(d.get(p..p.checked_add(2)?)?.try_into().unwrap()))
}
fn u32_at(d: &[u8], p: usize) -> Option<usize> {
    Some(u32::from_le_bytes(d.get(p..p.checked_add(4)?)?.try_into().unwrap()) as usize)
}

/// _codepage_name(): windows kodlap szam -> letezo Python kodlapnev (ismeretlen: cp1252)
fn codepage_name(cp: usize) -> String {
    let name = match cp {
        1200 => "utf-16-le", 1201 => "utf-16-be", 12000 => "utf-32-le", 12001 => "utf-32-be",
        65000 => "utf-7", 65001 => "utf-8",
        20127 => "ascii", 20866 => "koi8-r", 21866 => "koi8-u",
        10000 => "mac-roman", 10006 => "mac-greek", 10007 => "mac-cyrillic", 10029 => "mac-latin2",
        10079 => "mac-iceland", 10081 => "mac-turkish",
        50220..=50222 => "iso-2022-jp", 50225 => "iso-2022-kr",
        51932 => "euc-jp", 51949 => "euc-kr", 52936 => "hz", 54936 => "gb18030",
        _ => "",
    };
    let name = match cp {
        _ if !name.is_empty() => name.to_string(),
        28591..=28606 if cp != 28602 => format!("iso-8859-{}", cp - 28590),
        _ => format!("cp{cp}"),
    };
    if lookup(&name).is_some() { name } else { "cp1252".to_string() }
}

/// bytes.decode(codepage, 'replace')
fn decode_replace(d: &[u8], codepage: &str) -> String {
    decode_name(d, codepage, Errors::Replace).unwrap_or_else(|_| decode_utf8(d, Errors::Replace))
}

/// egy MAPI property erteke: UNICODE_STRING -> mar dekodolt szoveg, minden mas nyers byte-ok
enum Val<'a> {
    Str(String),
    Bytes(&'a [u8]),
}

/// a html torzs: szoveg, vagy a kodlap szerint kesobb dekodolando byte-ok (a kodlap a listaban a torzs utan is johet)
enum Html {
    Str(String),
    Bytes(Vec<u8>),
}

#[derive(Default)]
struct Props {
    html: Option<Html>,
    rtf: Option<Vec<u8>>,
    codepage: Option<String>,
}

fn raw(values: &[Val]) -> Vec<u8> {
    values.iter().flat_map(|v| if let Val::Bytes(b) = v { *b } else { &b""[..] }).copied().collect()
}

/// _decode_one_prop(): az uj offset; None: csonka adat vagy ismeretlen tipus, nem lehet folytatni
fn decode_prop(d: &[u8], mut p: usize, props: &mut Props) -> Option<usize> {
    let n = d.len();
    let mut typ = u16_at(d, p)?;
    let name = u16_at(d, p + 2)?;
    p += 4;
    if name >= 0x8000 {
        // named (GUID-hoz kotott) property fejlece
        p += 16;
        let kind = u32_at(d, p)?;
        p += 4;
        if kind == 0 {
            p += 4;
        } else {
            let len = u32_at(d, p)?;
            p += 4 + len.next_multiple_of(4);
        }
    }
    let multi = typ & 0x1000 != 0;
    let mut count = 1;
    if multi {
        typ ^= 0x1000;
        count = u32_at(d, p)?;
        p += 4;
    }
    let mut values: Vec<Val> = Vec::new();
    let fixed = match typ {
        0x0002 | 0x000b => 2,
        0x0003 | 0x0004 | 0x000a => 4,
        0x0005 | 0x0006 | 0x0007 | 0x0014 | 0x0040 => 8,
        0x0048 => 16,
        _ => 0,
    };
    match typ {
        _ if fixed > 0 => {
            if p + fixed * count > n {
                count = n.saturating_sub(p) / fixed; // hibas darabszam: csak ami belefer
            }
            for _ in 0..count {
                values.push(Val::Bytes(&d[p..p + fixed]));
                p += fixed;
            }
        }
        0x001e | 0x001f | 0x000d | 0x0102 | 0x0000 => {
            for _ in 0..count {
                let mut nvals = 1;
                if p + 4 > n {
                    break; // hibas darabszam, elfogyott az adat
                }
                if !multi {
                    nvals = u32_at(d, p)?;
                    p += 4;
                }
                for _ in 0..nvals {
                    let Some(len) = u32_at(d, p) else { break };
                    p += 4;
                    let item = &d[p.min(n)..(p + len).min(n)];
                    values.push(if typ == 0x001f {
                        Val::Str(decode_replace(item, "utf-16-le").trim_start_matches('\u{feff}').to_string())
                    } else {
                        Val::Bytes(if typ == 0x000d { item.get(16..).unwrap_or(b"") } else { item }) // OBJECT: az IID levagasa
                    });
                    p += len.next_multiple_of(4);
                }
            }
        }
        0x0001 => {}
        _ => return None,
    }
    if count % 2 == 1 && fixed == 2 {
        p += 2; // a SHORT / BOOLEAN ertekek 4 byte-ra igazitasa
    }
    match name {
        0x1013 => {
            props.html = Some(if let Some(Val::Str(_)) = values.first() {
                Html::Str(values.iter().map(|v| if let Val::Str(s) = v { s.trim_end_matches('\0') } else { "" }).collect())
            } else {
                Html::Bytes(raw(&values))
            })
        }
        0x1009 if !matches!(values.first(), Some(Val::Str(_))) => props.rtf = Some(raw(&values)),
        0x3fde => {
            if let Some(Val::Bytes(b)) = values.first() {
                if let Some(cp) = u32_at(b, 0) {
                    props.codepage = Some(codepage_name(cp));
                }
            }
        }
        _ => {}
    }
    Some(p)
}

/// _plausible_hdr(): ertelmes attributum fejlec kezdodik-e p-nel (a checksumot nem nezi)
fn plausible(d: &[u8], p: usize) -> bool {
    p + 11 <= d.len()
        && matches!(d[p], 1 | 2)
        && u16_at(d, p + 3).unwrap() <= 9
        && matches!(d[p + 2], 0x00 | 0x80 | 0x90)
        && p + 11 + u32_at(d, p + 5).unwrap() <= d.len()
}

fn checksum_ok(d: &[u8], p: usize, len: usize) -> bool {
    let sum: u64 = d[p + 9..p + 9 + len].iter().map(|&b| b as u64).sum();
    Some((sum & 0xffff) as u16) == u16_at(d, p + 9 + len)
}

/// _resync(): a kovetkezo ep (ertelmes fejlecu es jo checksumu) attributum helye; budget: ennyi byte-ot checksumolhatunk meg
fn resync(d: &[u8], start: usize, budget: &mut i64) -> Option<usize> {
    for p in (start..d.len()).filter(|&p| plausible(d, p)) {
        let len = u32_at(d, p + 5).unwrap();
        let q = p + 11 + len;
        if len > RESYNC_SMALL && q < d.len() && !plausible(d, q) {
            continue;
        }
        *budget -= len as i64;
        if *budget < 0 {
            return None;
        }
        if checksum_ok(d, p, len) {
            return Some(p);
        }
    }
    None
}

/// parse_tnef_body(); None: nem TNEF
pub fn parse_tnef_body(d: &[u8]) -> Option<Tnef> {
    let n = d.len();
    if n < 6 || u32_at(d, 0) != Some(0x223e9f78) {
        return None;
    }
    let mut out = Props::default();
    let mut oem = "cp1252".to_string();
    let mut budget = 2 * n as i64 + 1024 * 1024;
    let mut p = 6;
    while p + 11 <= n {
        let level = d[p];
        let name = u16_at(d, p + 1).unwrap();
        let len = u32_at(d, p + 5).unwrap();
        let mut end = p + 9 + len;
        let mut next = p + 11 + len;
        // lehetetlen hossz, vagy utana nem ertelmes fejlec jon (es a checksum sem jo): a kovetkezo ep attributumig tart
        if next > n || (next < n && !plausible(d, next) && !checksum_ok(d, p, len)) {
            match resync(d, p + 9, &mut budget) {
                Some(x) => {
                    end = (p + 9).max(x - 2);
                    next = x;
                }
                None => {
                    end = n;
                    next = n;
                }
            }
        }
        let obj = &d[p + 9..end];
        if level == LVL_MESSAGE && name == ATT_OEM_CODEPAGE {
            if let Some(cp) = u32_at(obj, 0) {
                oem = codepage_name(cp);
            }
        } else if level == LVL_MESSAGE && name == ATT_MAPI_PROPS {
            if let Some(count) = u32_at(obj, 0) {
                let mut q = 4;
                for _ in 0..count {
                    if q + 4 > obj.len() {
                        break;
                    }
                    let Some(x) = decode_prop(obj, q, &mut out) else { break };
                    q = x;
                }
            }
        }
        p = next;
    }
    let cp = out.codepage.as_deref().unwrap_or(&oem);
    let htmlbody = out.html.map(|h| {
        let s = match h {
            Html::Str(s) => s,
            Html::Bytes(b) => decode_replace(&b, cp).trim_start_matches('\u{feff}').to_string(),
        };
        s.trim_end_matches('\0').to_string()
    });
    let rtfbody = out.rtf.filter(|r| !r.is_empty()).and_then(|r| decompress_rtf(&r));
    Some(Tnef { htmlbody, rtfbody, codepage: out.codepage })
}

const DICT: usize = 4096;
const RTF_INIT_DICT: &[u8] = b"{\\rtf1\\ansi\\mac\\deff0\\deftab720{\\fonttbl;}{\\f0\\fnil \\froman \\fswiss \\fmodern \\fscript \\fdecor MS Sans SerifSymbolArialTimes New RomanCourier{\\colortbl\\red0\\green0\\blue0\r\n\\par \\pard\\plain\\f0\\fs20\\b\\i\\u\\tab\\tx";

/// decompress_rtf(): LZFu-tomoritett RTF kibontasa (a CRC-t szandekosan nem nezi); None: ismeretlen tomorites vagy tul rovid adat
fn decompress_rtf(d: &[u8]) -> Option<Vec<u8>> {
    if d.len() < 16 {
        return None;
    }
    let comp_size = u32_at(d, 0)?;
    let raw_size = u32_at(d, 4)?;
    let body = &d[16..];
    // a Python read(comp_size - 12)-je: negativ meretnel mindent olvas
    let body = if comp_size < 12 { body } else { &body[..body.len().min(comp_size - 12)] };
    match &d[8..12] {
        b"MELA" => return Some(body[..body.len().min(raw_size)].to_vec()),
        b"LZFu" => {}
        _ => return None,
    }
    let mut dict = [b' '; DICT];
    dict[..RTF_INIT_DICT.len()].copy_from_slice(RTF_INIT_DICT);
    let mut w = RTF_INIT_DICT.len();
    let mut out = Vec::with_capacity(raw_size.min(body.len() * 8));
    let mut put = |dict: &mut [u8; DICT], w: &mut usize, c: u8| {
        out.push(c);
        dict[*w] = c;
        *w = (*w + 1) % DICT;
    };
    let mut p = 0;
    'outer: while p < body.len() {
        let control = body[p];
        p += 1;
        for bit in 0..8 {
            if control >> bit & 1 == 1 {
                let Some(t) = body.get(p..p + 2) else { break 'outer }; // csonka adat: ami eddig kijott
                p += 2;
                let token = u16::from_be_bytes([t[0], t[1]]) as usize;
                let offset = token >> 4;
                if offset == w {
                    break 'outer;
                }
                for step in 0..(token & 15) + 2 {
                    let c = dict[(offset + step) % DICT];
                    put(&mut dict, &mut w, c);
                }
            } else {
                let Some(&c) = body.get(p) else { break 'outer };
                p += 1;
                put(&mut dict, &mut w, c);
            }
        }
    }
    Some(out)
}
