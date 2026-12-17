// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The Leptron contributors

//! Android vector `pathData` (SVG path syntax) to a tiny-skia path.

use tiny_skia::{Path, PathBuilder};

/// Most numbers one path may contain; larger paths are refused.
pub const MAX_NUMBERS: usize = 200_000;

struct Scanner<'a> {
    bytes: &'a [u8],
    pos: usize,
    numbers: usize,
}

impl<'a> Scanner<'a> {
    fn skip_separators(&mut self) {
        while self.pos < self.bytes.len() && matches!(self.bytes[self.pos], b' ' | b',' | b'\t' | b'\n' | b'\r') {
            self.pos += 1;
        }
    }

    fn command(&mut self) -> Option<u8> {
        self.skip_separators();
        let c = *self.bytes.get(self.pos)?;
        if c.is_ascii_alphabetic() && c != b'e' && c != b'E' {
            self.pos += 1;
            Some(c)
        } else {
            None
        }
    }

    fn at_number(&mut self) -> bool {
        self.skip_separators();
        matches!(self.bytes.get(self.pos), Some(b'0'..=b'9' | b'-' | b'+' | b'.'))
    }

    fn number(&mut self) -> Result<f32, String> {
        self.skip_separators();
        self.numbers += 1;
        if self.numbers > MAX_NUMBERS {
            return Err("vector path is too large".into());
        }
        let start = self.pos;
        let b = self.bytes;
        if matches!(b.get(self.pos), Some(b'-' | b'+')) {
            self.pos += 1;
        }
        let mut digits = false;
        while matches!(b.get(self.pos), Some(b'0'..=b'9')) {
            self.pos += 1;
            digits = true;
        }
        if b.get(self.pos) == Some(&b'.') {
            self.pos += 1;
            while matches!(b.get(self.pos), Some(b'0'..=b'9')) {
                self.pos += 1;
                digits = true;
            }
        }
        if !digits {
            return Err("bad number in vector path".into());
        }
        if matches!(b.get(self.pos), Some(b'e' | b'E')) {
            let mark = self.pos;
            self.pos += 1;
            if matches!(b.get(self.pos), Some(b'-' | b'+')) {
                self.pos += 1;
            }
            if matches!(b.get(self.pos), Some(b'0'..=b'9')) {
                while matches!(b.get(self.pos), Some(b'0'..=b'9')) {
                    self.pos += 1;
                }
            } else {
                self.pos = mark;
            }
        }
        let text = std::str::from_utf8(&b[start..self.pos]).map_err(|_| "bad number in vector path")?;
        let value: f32 = text.parse().map_err(|_| "bad number in vector path")?;
        if !value.is_finite() {
            return Err("bad number in vector path".into());
        }
        Ok(value)
    }

    // Arc flags may be written without separators: "a1 1 0 011 1".
    fn flag(&mut self) -> Result<bool, String> {
        self.skip_separators();
        let value = match self.bytes.get(self.pos) {
            Some(b'0') => false,
            Some(b'1') => true,
            _ => return Err("bad arc flag in vector path".into()),
        };
        self.pos += 1;
        Ok(value)
    }
}

pub fn parse(data: &str) -> Result<Option<Path>, String> {
    let mut s = Scanner { bytes: data.as_bytes(), pos: 0, numbers: 0 };
    let mut pb = PathBuilder::new();
    let (mut x, mut y) = (0.0f32, 0.0f32);
    let (mut start_x, mut start_y) = (0.0f32, 0.0f32);
    // Reflection points for S/s and T/t.
    let mut last_cubic: Option<(f32, f32)> = None;
    let mut last_quad: Option<(f32, f32)> = None;
    let mut open = false;
    let mut command = match s.command() {
        Some(c) => c,
        None => {
            s.skip_separators();
            return if s.pos >= s.bytes.len() { Ok(None) } else { Err("vector path must start with a command".into()) };
        }
    };
    loop {
        let relative = command.is_ascii_lowercase();
        let (ox, oy) = if relative { (x, y) } else { (0.0, 0.0) };
        let mut cubic = None;
        let mut quad = None;
        match command.to_ascii_uppercase() {
            b'M' => {
                x = ox + s.number()?;
                y = oy + s.number()?;
                pb.move_to(x, y);
                open = true;
                start_x = x;
                start_y = y;
                // Further pairs after a move are implicit line-tos.
                command = if relative { b'l' } else { b'L' };
                if !s.at_number() {
                    match s.command() {
                        Some(c) => command = c,
                        None => break,
                    }
                }
                last_cubic = None;
                last_quad = None;
                continue;
            }
            b'L' => {
                x = ox + s.number()?;
                y = oy + s.number()?;
                ensure_open(&mut pb, &mut open, start_x, start_y);
                pb.line_to(x, y);
            }
            b'H' => {
                x = ox + s.number()?;
                ensure_open(&mut pb, &mut open, start_x, start_y);
                pb.line_to(x, y);
            }
            b'V' => {
                y = oy + s.number()?;
                ensure_open(&mut pb, &mut open, start_x, start_y);
                pb.line_to(x, y);
            }
            b'C' => {
                let (x1, y1) = (ox + s.number()?, oy + s.number()?);
                let (x2, y2) = (ox + s.number()?, oy + s.number()?);
                let (nx, ny) = (ox + s.number()?, oy + s.number()?);
                ensure_open(&mut pb, &mut open, start_x, start_y);
                pb.cubic_to(x1, y1, x2, y2, nx, ny);
                cubic = Some((x2, y2));
                x = nx;
                y = ny;
            }
            b'S' => {
                let (x1, y1) = match last_cubic { Some((cx, cy)) => (2.0 * x - cx, 2.0 * y - cy), None => (x, y) };
                let (x2, y2) = (ox + s.number()?, oy + s.number()?);
                let (nx, ny) = (ox + s.number()?, oy + s.number()?);
                ensure_open(&mut pb, &mut open, start_x, start_y);
                pb.cubic_to(x1, y1, x2, y2, nx, ny);
                cubic = Some((x2, y2));
                x = nx;
                y = ny;
            }
            b'Q' => {
                let (x1, y1) = (ox + s.number()?, oy + s.number()?);
                let (nx, ny) = (ox + s.number()?, oy + s.number()?);
                ensure_open(&mut pb, &mut open, start_x, start_y);
                pb.quad_to(x1, y1, nx, ny);
                quad = Some((x1, y1));
                x = nx;
                y = ny;
            }
            b'T' => {
                let (x1, y1) = match last_quad { Some((qx, qy)) => (2.0 * x - qx, 2.0 * y - qy), None => (x, y) };
                let (nx, ny) = (ox + s.number()?, oy + s.number()?);
                ensure_open(&mut pb, &mut open, start_x, start_y);
                pb.quad_to(x1, y1, nx, ny);
                quad = Some((x1, y1));
                x = nx;
                y = ny;
            }
            b'A' => {
                let rx = s.number()?;
                let ry = s.number()?;
                let rotation = s.number()?;
                let large = s.flag()?;
                let sweep = s.flag()?;
                let (nx, ny) = (ox + s.number()?, oy + s.number()?);
                ensure_open(&mut pb, &mut open, start_x, start_y);
                arc(&mut pb, x, y, rx, ry, rotation, large, sweep, nx, ny);
                x = nx;
                y = ny;
            }
            b'Z' => {
                if open {
                    pb.close();
                    open = false;
                }
                x = start_x;
                y = start_y;
                last_cubic = None;
                last_quad = None;
                match s.command() {
                    Some(c) => {
                        command = c;
                        continue;
                    }
                    None => {
                        s.skip_separators();
                        if s.pos >= s.bytes.len() {
                            break;
                        }
                        return Err("unexpected data after a close in vector path".into());
                    }
                }
            }
            _ => return Err(format!("unsupported vector path command {:?}", command as char)),
        }
        last_cubic = cubic;
        last_quad = quad;
        if s.at_number() {
            continue; // the same command repeats
        }
        match s.command() {
            Some(c) => command = c,
            None => {
                s.skip_separators();
                if s.pos >= s.bytes.len() {
                    break;
                }
                return Err("unexpected data in vector path".into());
            }
        }
    }
    Ok(pb.finish())
}

// After a close, drawing continues from the subpath's start.
fn ensure_open(pb: &mut PathBuilder, open: &mut bool, x: f32, y: f32) {
    if !*open {
        pb.move_to(x, y);
        *open = true;
    }
}

/// SVG endpoint arc (F.6.5 of the SVG specification) as cubic segments.
#[allow(clippy::too_many_arguments)]
fn arc(pb: &mut PathBuilder, x1: f32, y1: f32, rx: f32, ry: f32, rotation: f32, large: bool, sweep: bool, x2: f32, y2: f32) {
    let (x1, y1, x2, y2) = (x1 as f64, y1 as f64, x2 as f64, y2 as f64);
    let mut rx = (rx as f64).abs();
    let mut ry = (ry as f64).abs();
    if rx == 0.0 || ry == 0.0 || (x1 == x2 && y1 == y2) {
        pb.line_to(x2 as f32, y2 as f32);
        return;
    }
    let phi = (rotation as f64).to_radians();
    let (sin_phi, cos_phi) = phi.sin_cos();
    let dx = (x1 - x2) / 2.0;
    let dy = (y1 - y2) / 2.0;
    let x1p = cos_phi * dx + sin_phi * dy;
    let y1p = -sin_phi * dx + cos_phi * dy;
    let lambda = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry);
    if lambda > 1.0 {
        let scale = lambda.sqrt();
        rx *= scale;
        ry *= scale;
    }
    let numerator = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p;
    let denominator = rx * rx * y1p * y1p + ry * ry * x1p * x1p;
    let mut factor = (numerator / denominator).max(0.0).sqrt();
    if large == sweep {
        factor = -factor;
    }
    let cxp = factor * rx * y1p / ry;
    let cyp = -factor * ry * x1p / rx;
    let cx = cos_phi * cxp - sin_phi * cyp + (x1 + x2) / 2.0;
    let cy = sin_phi * cxp + cos_phi * cyp + (y1 + y2) / 2.0;
    let angle = |ux: f64, uy: f64, vx: f64, vy: f64| {
        let dot = ux * vx + uy * vy;
        let len = (ux * ux + uy * uy).sqrt() * (vx * vx + vy * vy).sqrt();
        let mut a = (dot / len).clamp(-1.0, 1.0).acos();
        if ux * vy - uy * vx < 0.0 {
            a = -a;
        }
        a
    };
    let theta1 = angle(1.0, 0.0, (x1p - cxp) / rx, (y1p - cyp) / ry);
    let mut delta = angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry);
    if !sweep && delta > 0.0 {
        delta -= std::f64::consts::TAU;
    } else if sweep && delta < 0.0 {
        delta += std::f64::consts::TAU;
    }
    let segments = (delta.abs() / std::f64::consts::FRAC_PI_2).ceil().max(1.0) as usize;
    let step = delta / segments as f64;
    let k = 4.0 / 3.0 * (step / 4.0).tan();
    let point = |t: f64| {
        let (s, c) = t.sin_cos();
        (cx + rx * c * cos_phi - ry * s * sin_phi, cy + rx * c * sin_phi + ry * s * cos_phi)
    };
    let derivative = |t: f64| {
        let (s, c) = t.sin_cos();
        (-rx * s * cos_phi - ry * c * sin_phi, -rx * s * sin_phi + ry * c * cos_phi)
    };
    let mut t = theta1;
    for i in 0..segments {
        let t2 = t + step;
        let (px, py) = point(t);
        let (dx1, dy1) = derivative(t);
        let (qx, qy) = if i + 1 == segments { (x2, y2) } else { point(t2) };
        let (dx2, dy2) = derivative(t2);
        pb.cubic_to((px + k * dx1) as f32, (py + k * dy1) as f32,
                    (qx - k * dx2) as f32, (qy - k * dy2) as f32, qx as f32, qy as f32);
        t = t2;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn bounds(data: &str) -> (f32, f32, f32, f32) {
        let b = parse(data).unwrap().unwrap().bounds();
        (b.left(), b.top(), b.right(), b.bottom())
    }

    #[test]
    fn compact_numbers_and_implicit_lines() {
        assert_eq!(bounds("M0,0L10-5.5.5 20z"), (0.0, -5.5, 10.0, 20.0));
        assert_eq!(bounds("m1 1 2 0 0 2z"), (1.0, 1.0, 3.0, 3.0));
        assert_eq!(bounds("M0 0h4v4H0Z"), (0.0, 0.0, 4.0, 4.0));
    }

    #[test]
    fn arcs_with_packed_flags() {
        let (l, t, r, b) = bounds("M0 10a10 10 0 1020 0a10 10 0 10-20 0");
        assert!((l - 0.0).abs() < 0.01 && (r - 20.0).abs() < 0.01, "{l} {r}");
        assert!((t - 0.0).abs() < 0.2 && (b - 20.0).abs() < 0.2, "{t} {b}");
    }

    #[test]
    fn bad_input_is_refused() {
        assert!(parse("M0 0 L").is_err());
        assert!(parse("X1 2").is_err());
        assert!(parse("1 2").is_err());
        assert!(parse("").unwrap().is_none());
    }
}
