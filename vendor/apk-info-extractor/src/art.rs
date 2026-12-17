// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The Leptron contributors

//! App artwork: the launcher icon and TV banner rendered from an APK's
//! resources, and generated Steam covers (the icon on a two-colour gradient,
//! no text). Anything this renderer does not understand is refused, and the
//! next candidate is tried; the last resort is a generic icon.

use crate::pathdata;
use crate::resources::Resources;
use asc_arsc::Config;
use asc_axml::{Attribute, Element};
use std::fs::File;
use std::io::{Cursor, Read};
use std::path::Path as FsPath;
use tiny_skia::{
    Color, FillRule, FilterQuality, GradientStop, LineCap, LineJoin, LinearGradient, Mask, Paint, Path, PathBuilder,
    Pixmap, PixmapPaint, Point, RadialGradient, Rect, Shader, SpreadMode, Stroke, Transform,
};
use zip::ZipArchive;

const ENTRY_LIMIT: u64 = 8 * 1024 * 1024;
const READ_BUDGET: u64 = 64 * 1024 * 1024;
const MAX_SIDE: u32 = 4096;
const MAX_DEPTH: usize = 12;
const MAX_ELEMENTS: usize = 20_000;
const ICON: u32 = 512;

const TYPE_REFERENCE: u8 = 0x01;
const TYPE_ATTRIBUTE: u8 = 0x02;
const TYPE_STRING: u8 = 0x03;
const TYPE_FLOAT: u8 = 0x04;
const TYPE_DIMENSION: u8 = 0x05;
const TYPE_FRACTION: u8 = 0x06;
const TYPE_DYNAMIC_REFERENCE: u8 = 0x07;
const TYPE_INT_DEC: u8 = 0x10;
const TYPE_INT_HEX: u8 = 0x11;
const TYPE_INT_BOOLEAN: u8 = 0x12;

/// Resource ids to try, best first.
pub struct Candidates {
    pub icons: Vec<u32>,
    pub banners: Vec<u32>,
}

/// A typed value: from an XML attribute or the resource table.
#[derive(Clone, Debug)]
struct Val {
    kind: u8,
    data: u32,
    text: Option<String>,
    archive: Option<String>,
}

impl Val {
    fn of(attribute: &Attribute) -> Val {
        Val { kind: attribute.kind, data: attribute.data,
              text: (attribute.kind == TYPE_STRING).then(|| attribute.value.clone()), archive: None }
    }
}

struct Archives {
    open: Vec<(String, Option<ZipArchive<File>>)>,
    budget: u64,
}

impl Archives {
    fn new(paths: Vec<String>) -> Archives {
        let open = paths.into_iter().map(|path| {
            let zip = File::open(&path).ok().and_then(|file| ZipArchive::new(file).ok());
            (path, zip)
        }).collect();
        Archives { open, budget: READ_BUDGET }
    }

    /// `name` from `preferred` (the archive whose table named it), else from
    /// the first other archive that has it.
    fn read(&mut self, preferred: Option<&str>, name: &str) -> Result<Vec<u8>, String> {
        let mut order: Vec<usize> = (0..self.open.len()).collect();
        if let Some(preferred) = preferred {
            order.sort_by_key(|&i| self.open[i].0 != preferred);
        }
        for i in order {
            let Some(zip) = self.open[i].1.as_mut() else { continue };
            let Ok(entry) = zip.by_name(name) else { continue };
            let cap = ENTRY_LIMIT.min(self.budget);
            let mut bytes = Vec::new();
            entry.take(cap + 1).read_to_end(&mut bytes).map_err(|e| format!("{name}: {e}"))?;
            self.budget -= cap.min(bytes.len() as u64);
            if bytes.len() as u64 > cap {
                return Err(format!("{name} is too large"));
            }
            return Ok(bytes);
        }
        Err(format!("{name} is missing"))
    }
}

/// A paint described by an Android colour, colour state list or gradient.
#[derive(Clone)]
enum Fill {
    Solid(Color),
    Linear { start: (f32, f32), end: (f32, f32), stops: Vec<(f32, Color)>, mode: SpreadMode },
    Radial { center: (f32, f32), radius: f32, stops: Vec<(f32, Color)>, mode: SpreadMode },
}

impl Fill {
    // tiny-skia applies the drawing transform to the shader as well, so
    // gradient points stay in the path's own coordinates.
    fn shader(&self, opacity: f32) -> Option<Shader<'static>> {
        let transform = Transform::identity();
        let stop = |(position, color): &(f32, Color)| {
            let mut color = *color;
            color.apply_opacity(opacity);
            GradientStop::new(*position, color)
        };
        match self {
            Fill::Solid(color) => {
                let mut color = *color;
                color.apply_opacity(opacity);
                Some(Shader::SolidColor(color))
            }
            Fill::Linear { start, end, stops, mode } => LinearGradient::new(
                Point::from_xy(start.0, start.1), Point::from_xy(end.0, end.1),
                stops.iter().map(stop).collect(), *mode, transform),
            Fill::Radial { center, radius, stops, mode } => RadialGradient::new(
                Point::from_xy(center.0, center.1), 0.0, Point::from_xy(center.0, center.1), radius.max(0.01),
                stops.iter().map(stop).collect(), *mode, transform),
        }
    }
}

struct Ctx<'a> {
    resources: &'a Resources,
    archives: Archives,
    request: Config,
    depth: usize,
    elements: usize,
    kind: &'static str,
}

fn argb(word: u32) -> Color {
    Color::from_rgba8((word >> 16) as u8, (word >> 8) as u8, word as u8, (word >> 24) as u8)
}

fn is_color(kind: u8) -> bool {
    (0x1c..=0x1f).contains(&kind)
}

impl<'a> Ctx<'a> {
    fn enter(&mut self) -> Result<(), String> {
        self.depth += 1;
        self.elements += 1;
        if self.depth > MAX_DEPTH {
            return Err("drawable nesting is too deep".into());
        }
        if self.elements > MAX_ELEMENTS {
            return Err("drawable has too many elements".into());
        }
        Ok(())
    }

    fn resolve(&self, value: Val) -> Result<Val, String> {
        match value.kind {
            TYPE_REFERENCE | TYPE_DYNAMIC_REFERENCE => {
                let found = self.resources.value(value.data, &self.request)
                    .ok_or_else(|| format!("resource 0x{:08x} is not available", value.data))?;
                Ok(Val { kind: found.kind, data: found.data, text: found.string, archive: Some(found.archive) })
            }
            TYPE_ATTRIBUTE => Err("theme attributes are not supported".into()),
            _ => Ok(value),
        }
    }

    fn number(&self, attribute: Option<&Attribute>, default: f32) -> Result<f32, String> {
        let Some(attribute) = attribute else { return Ok(default) };
        let value = self.resolve(Val::of(attribute))?;
        let number = match value.kind {
            TYPE_FLOAT => f32::from_bits(value.data),
            TYPE_DIMENSION | TYPE_FRACTION => asc_arsc::complex_to_float(value.data),
            TYPE_INT_DEC | TYPE_INT_HEX => value.data as i32 as f32,
            TYPE_STRING => value.text.as_deref().unwrap_or("").trim().parse().map_err(|_| "bad number")?,
            _ => return Err(format!("unexpected number type {}", value.kind)),
        };
        if number.is_finite() { Ok(number) } else { Err("number is not finite".into()) }
    }

    fn int(&self, attribute: Option<&Attribute>, default: i64) -> Result<i64, String> {
        let Some(attribute) = attribute else { return Ok(default) };
        let value = self.resolve(Val::of(attribute))?;
        match value.kind {
            TYPE_INT_DEC | TYPE_INT_HEX => Ok(value.data as i32 as i64),
            TYPE_INT_BOOLEAN => Ok((value.data != 0) as i64),
            TYPE_STRING => {
                let text = value.text.unwrap_or_default();
                match text.trim() {
                    "evenOdd" => Ok(1),
                    "nonZero" => Ok(0),
                    t => t.parse().map_err(|_| format!("bad integer {t:?}")),
                }
            }
            _ => Err(format!("unexpected integer type {}", value.kind)),
        }
    }

    // A size in dp (dimension) or a fraction of `whole` (fraction).
    fn length(&self, attribute: Option<&Attribute>, whole: f32, dp: f32) -> Result<f32, String> {
        let Some(attribute) = attribute else { return Ok(0.0) };
        let value = self.resolve(Val::of(attribute))?;
        let amount = asc_arsc::complex_to_float(value.data);
        match value.kind {
            TYPE_FRACTION => Ok(amount * whole),
            TYPE_DIMENSION => Ok(amount * dp),
            TYPE_FLOAT => Ok(f32::from_bits(value.data) * whole),
            _ => self.number(Some(attribute), 0.0).map(|n| n * dp),
        }
    }

    /// A fill for a colour attribute: a colour, a colour state list or a
    /// gradient resource. None for a missing or transparent value.
    fn fill(&mut self, attribute: Option<&Attribute>) -> Result<Option<Fill>, String> {
        let Some(attribute) = attribute else { return Ok(None) };
        self.fill_value(Val::of(attribute))
    }

    fn fill_value(&mut self, value: Val) -> Result<Option<Fill>, String> {
        let value = self.resolve(value)?;
        if is_color(value.kind) {
            return Ok(Some(Fill::Solid(argb(value.data))));
        }
        if value.kind == TYPE_STRING {
            let text = value.text.clone().unwrap_or_default();
            if let Some(hex) = text.strip_prefix('#') {
                return parse_hex(hex).map(|c| Some(Fill::Solid(c))).ok_or_else(|| format!("bad colour {text:?}"));
            }
            if text.ends_with(".xml") {
                let root = self.xml(&value)?;
                self.enter()?;
                let result = self.fill_element(&root);
                self.depth -= 1;
                return result;
            }
        }
        if value.kind == 0 {
            return Ok(None);
        }
        Err(format!("unsupported colour value type {}", value.kind))
    }

    fn fill_element(&mut self, element: &Element) -> Result<Option<Fill>, String> {
        match element.name.as_str() {
            "selector" => {
                // The item for no state: the first without state attributes.
                let item = element.children_named("item")
                    .find(|item| !item.attrs.iter().any(|a| a.name.starts_with("state_")))
                    .ok_or("colour state list has no default")?;
                let mut fill = self.fill(item.android("color"))?;
                let alpha = self.number(item.android("alpha"), 1.0)?;
                if let Some(Fill::Solid(color)) = fill.as_mut() {
                    color.apply_opacity(alpha.clamp(0.0, 1.0));
                }
                Ok(fill)
            }
            "gradient" => self.gradient(element, None).map(Some),
            other => Err(format!("unsupported colour resource <{other}>")),
        }
    }

    // A vector <gradient> (coordinates in viewport units), or a shape's
    // gradient when `bounds` is given (coordinates relative to it).
    fn gradient(&mut self, element: &Element, bounds: Option<Rect>) -> Result<Fill, String> {
        let mut stops = Vec::new();
        for item in element.children_named("item") {
            let offset = self.number(item.android("offset"), 0.0)?.clamp(0.0, 1.0);
            let Some(Fill::Solid(color)) = self.fill(item.android("color"))? else {
                return Err("gradient item without a colour".into());
            };
            stops.push((offset, color));
        }
        if stops.is_empty() {
            let mut ends = Vec::new();
            for name in ["startColor", "centerColor", "endColor"] {
                if let Some(Fill::Solid(color)) = self.fill(element.android(name))? {
                    ends.push((name, color));
                }
            }
            for (name, color) in ends {
                let at = match name { "startColor" => 0.0, "centerColor" => 0.5, _ => 1.0 };
                stops.push((at, color));
            }
        }
        if stops.is_empty() {
            return Err("gradient has no colours".into());
        }
        let mode = match self.int(element.android("tileMode"), 0)? {
            1 => SpreadMode::Repeat,
            2 => SpreadMode::Reflect,
            _ => SpreadMode::Pad,
        };
        let kind = self.int(element.android("type"), 0)?;
        match bounds {
            None => {
                let num = |ctx: &Self, name: &str| ctx.number(element.android(name), 0.0);
                match kind {
                    0 => Ok(Fill::Linear { start: (num(self, "startX")?, num(self, "startY")?),
                                           end: (num(self, "endX")?, num(self, "endY")?), stops, mode }),
                    1 => Ok(Fill::Radial { center: (num(self, "centerX")?, num(self, "centerY")?),
                                           radius: num(self, "gradientRadius")?, stops, mode }),
                    _ => Ok(Fill::Solid(stops[0].1)),
                }
            }
            Some(r) => {
                let cx = r.x() + r.width() * self.number(element.android("centerX"), 0.5)?;
                let cy = r.y() + r.height() * self.number(element.android("centerY"), 0.5)?;
                match kind {
                    0 => {
                        let angle = self.number(element.android("angle"), 0.0)?.to_radians();
                        let (dx, dy) = (angle.cos() * r.width() / 2.0, -angle.sin() * r.height() / 2.0);
                        let (mx, my) = (r.x() + r.width() / 2.0, r.y() + r.height() / 2.0);
                        Ok(Fill::Linear { start: (mx - dx, my - dy), end: (mx + dx, my + dy), stops, mode })
                    }
                    1 => {
                        let radius = self.length(element.android("gradientRadius"), r.width().min(r.height()), 1.0)?;
                        Ok(Fill::Radial { center: (cx, cy), radius, stops, mode })
                    }
                    _ => Ok(Fill::Solid(stops[0].1)),
                }
            }
        }
    }

    fn xml(&mut self, value: &Val) -> Result<Element, String> {
        let name = value.text.as_deref().unwrap_or_default().to_string();
        let bytes = self.archives.read(value.archive.as_deref(), &name)?;
        asc_axml::parse_tree(&bytes, None).map_err(|e| format!("{name}: {e}"))
    }

    /// Draw a drawable value (colour, bitmap or XML drawable) into `rect`.
    fn draw_value(&mut self, value: Val, canvas: &mut Pixmap, rect: Rect, dp: f32) -> Result<(), String> {
        let value = self.resolve(value)?;
        self.enter()?;
        let result = (|| {
            if is_color(value.kind) {
                fill_rect(canvas, rect, &Fill::Solid(argb(value.data)), None);
                return Ok(());
            }
            let name = match (value.kind, value.text.as_deref()) {
                (TYPE_STRING, Some(name)) => name.to_string(),
                _ => return Err(format!("unsupported drawable value type {}", value.kind)),
            };
            let lower = name.to_ascii_lowercase();
            if lower.ends_with(".xml") {
                let root = self.xml(&value)?;
                return self.draw_element(&root, canvas, rect, dp);
            }
            if lower.ends_with(".9.png") {
                return Err("nine-patch images are not supported".into());
            }
            if lower.ends_with(".png") || lower.ends_with(".webp") {
                let bytes = self.archives.read(value.archive.as_deref(), &name)?;
                let bitmap = decode(&bytes)?;
                draw_bitmap(canvas, &bitmap, rect);
                if self.kind == "unknown" {
                    self.kind = "bitmap";
                }
                return Ok(());
            }
            Err(format!("unsupported drawable file {name}"))
        })();
        self.depth -= 1;
        result
    }

    // A drawable named by attribute `name`, or the element's first child.
    fn draw_child(&mut self, element: &Element, name: &str, canvas: &mut Pixmap, rect: Rect, dp: f32) -> Result<(), String> {
        if let Some(attribute) = element.android(name) {
            return self.draw_value(Val::of(attribute), canvas, rect, dp);
        }
        match element.children.first() {
            Some(child) => {
                self.enter()?;
                let result = self.draw_element(child, canvas, rect, dp);
                self.depth -= 1;
                result
            }
            None => Ok(()),
        }
    }

    fn draw_element(&mut self, element: &Element, canvas: &mut Pixmap, rect: Rect, dp: f32) -> Result<(), String> {
        match element.name.as_str() {
            "adaptive-icon" => {
                self.kind = "adaptive";
                // Layers are 108 dp with the visible 72 dp in the middle.
                let layer = Rect::from_xywh(rect.x() - rect.width() / 4.0, rect.y() - rect.height() / 4.0,
                                            rect.width() * 1.5, rect.height() * 1.5).ok_or("bad icon size")?;
                let mut layers = Pixmap::new(canvas.width(), canvas.height()).ok_or("bad icon size")?;
                let layer_dp = layer.width() / 108.0;
                for part in ["background", "foreground"] {
                    if let Some(child) = element.children_named(part).next() {
                        self.enter()?;
                        let result = self.draw_child(child, "drawable", &mut layers, layer, layer_dp);
                        self.depth -= 1;
                        result?;
                    }
                }
                let mask = rounded_mask(canvas.width(), canvas.height(), rect, 0.22)?;
                canvas.draw_pixmap(0, 0, layers.as_ref(), &PixmapPaint::default(), Transform::identity(), Some(&mask));
                Ok(())
            }
            "vector" => {
                if self.kind == "unknown" {
                    self.kind = "vector";
                }
                self.vector(element, canvas, rect)
            }
            "animated-vector" => self.draw_child(element, "drawable", canvas, rect, dp),
            "bitmap" => self.draw_child(element, "src", canvas, rect, dp),
            "color" => {
                if let Some(fill) = self.fill(element.android("color"))? {
                    fill_rect(canvas, rect, &fill, None);
                }
                Ok(())
            }
            "inset" => {
                let all = element.android("inset");
                let side = |ctx: &Self, name: &str, whole: f32| -> Result<f32, String> {
                    match element.android(name) {
                        Some(a) => ctx.length(Some(a), whole, dp),
                        None => ctx.length(all, whole, dp),
                    }
                };
                let (w, h) = (rect.width(), rect.height());
                let (l, t) = (side(self, "insetLeft", w)?, side(self, "insetTop", h)?);
                let (r, b) = (side(self, "insetRight", w)?, side(self, "insetBottom", h)?);
                let inner = Rect::from_ltrb(rect.left() + l, rect.top() + t, rect.right() - r, rect.bottom() - b)
                    .ok_or("inset leaves no room")?;
                self.draw_child(element, "drawable", canvas, inner, dp)
            }
            "layer-list" => {
                for item in element.children_named("item") {
                    let (w, h) = (rect.width(), rect.height());
                    let l = self.length(item.android("left"), w, dp)?;
                    let t = self.length(item.android("top"), h, dp)?;
                    let r = self.length(item.android("right"), w, dp)?;
                    let b = self.length(item.android("bottom"), h, dp)?;
                    let Some(inner) = Rect::from_ltrb(rect.left() + l, rect.top() + t, rect.right() - r, rect.bottom() - b)
                    else { continue };
                    self.enter()?;
                    let result = self.draw_child(item, "drawable", canvas, inner, dp);
                    self.depth -= 1;
                    result?;
                }
                Ok(())
            }
            "selector" => {
                let item = element.children_named("item")
                    .find(|item| !item.attrs.iter().any(|a| a.name.starts_with("state_")))
                    .ok_or("state list has no default item")?;
                self.draw_child(item, "drawable", canvas, rect, dp)
            }
            "shape" => self.shape(element, canvas, rect, dp),
            other => Err(format!("unsupported drawable <{other}>")),
        }
    }

    fn shape(&mut self, element: &Element, canvas: &mut Pixmap, rect: Rect, dp: f32) -> Result<(), String> {
        let oval = match self.int(element.android("shape"), 0)? {
            0 => false,
            1 => true,
            _ => return Err("only rectangle and oval shapes are supported".into()),
        };
        let mut radius = 0.0;
        if let Some(corners) = element.children_named("corners").next() {
            radius = self.length(corners.android("radius"), 0.0, dp)?;
        }
        let path = if oval {
            oval_path(rect)
        } else {
            rounded_rect(rect, radius.min(rect.width() / 2.0).min(rect.height() / 2.0))
        }.ok_or("bad shape")?;
        let fill = if let Some(gradient) = element.children_named("gradient").next() {
            Some(self.gradient(gradient, Some(rect))?)
        } else if let Some(solid) = element.children_named("solid").next() {
            self.fill(solid.android("color"))?
        } else {
            None
        };
        if let Some(fill) = fill {
            fill_path(canvas, &path, &fill, FillRule::Winding, Transform::identity(), 1.0, None);
        }
        if let Some(stroke) = element.children_named("stroke").next() {
            let width = self.length(stroke.android("width"), 0.0, dp)?;
            if let (Some(fill), true) = (self.fill(stroke.android("color"))?, width > 0.0) {
                if let Some(shader) = fill.shader(1.0) {
                    let paint = Paint { shader, anti_alias: true, ..Paint::default() };
                    canvas.stroke_path(&path, &paint, &Stroke { width, ..Stroke::default() }, Transform::identity(), None);
                }
            }
        }
        Ok(())
    }

    fn vector(&mut self, element: &Element, canvas: &mut Pixmap, rect: Rect) -> Result<(), String> {
        let vw = self.number(element.android("viewportWidth"), 0.0)?;
        let vh = self.number(element.android("viewportHeight"), 0.0)?;
        if !(vw > 0.0 && vh > 0.0 && vw < 1e6 && vh < 1e6) {
            return Err("vector has no usable viewport".into());
        }
        let alpha = self.number(element.android("alpha"), 1.0)?.clamp(0.0, 1.0);
        let base = Transform::from_row(rect.width() / vw, 0.0, 0.0, rect.height() / vh, rect.x(), rect.y());
        // Clip to the drawable's bounds, as Android does.
        let mut clip = Mask::new(canvas.width(), canvas.height()).ok_or("bad icon size")?;
        clip.fill_path(&PathBuilder::from_rect(rect), FillRule::Winding, false, Transform::identity());
        self.group(element, canvas, base, alpha, &clip)
    }

    fn group(&mut self, element: &Element, canvas: &mut Pixmap, transform: Transform, alpha: f32, clip: &Mask)
             -> Result<(), String> {
        let mut clip = clip.clone();
        for child in &element.children {
            self.enter()?;
            let result = (|| -> Result<(), String> {
                match child.name.as_str() {
                    "group" => {
                        let n = |ctx: &Self, name: &str, d: f32| ctx.number(child.android(name), d);
                        let (px, py) = (n(self, "pivotX", 0.0)?, n(self, "pivotY", 0.0)?);
                        let local = Transform::from_translate(n(self, "translateX", 0.0)? + px, n(self, "translateY", 0.0)? + py)
                            .pre_rotate(n(self, "rotation", 0.0)?)
                            .pre_scale(n(self, "scaleX", 1.0)?, n(self, "scaleY", 1.0)?)
                            .pre_translate(-px, -py);
                        self.group(child, canvas, transform.pre_concat(local), alpha, &clip)
                    }
                    "clip-path" => {
                        let data = path_data(child)?;
                        if let Some(path) = pathdata::parse(&data)? {
                            let mut shape = Mask::new(canvas.width(), canvas.height()).ok_or("bad icon size")?;
                            shape.fill_path(&path, FillRule::Winding, true, transform);
                            for (kept, new) in clip.data_mut().iter_mut().zip(shape.data()) {
                                *kept = ((*kept as u16 * *new as u16) / 255) as u8;
                            }
                        } else {
                            clip.data_mut().fill(0);
                        }
                        Ok(())
                    }
                    "path" => self.path(child, canvas, transform, alpha, &clip),
                    other => Err(format!("unsupported vector element <{other}>")),
                }
            })();
            self.depth -= 1;
            result?;
        }
        Ok(())
    }

    fn path(&mut self, element: &Element, canvas: &mut Pixmap, transform: Transform, alpha: f32, clip: &Mask)
            -> Result<(), String> {
        let data = path_data(element)?;
        let Some(path) = pathdata::parse(&data)? else { return Ok(()) };
        if let Some(fill) = self.fill(element.android("fillColor"))? {
            let opacity = alpha * self.number(element.android("fillAlpha"), 1.0)?.clamp(0.0, 1.0);
            let rule = if self.int(element.android("fillType"), 0)? == 1 { FillRule::EvenOdd } else { FillRule::Winding };
            fill_path(canvas, &path, &fill, rule, transform, opacity, Some(clip));
        }
        if let Some(fill) = self.fill(element.android("strokeColor"))? {
            let width = self.number(element.android("strokeWidth"), 0.0)?;
            if width > 0.0 {
                let opacity = alpha * self.number(element.android("strokeAlpha"), 1.0)?.clamp(0.0, 1.0);
                let stroke = Stroke {
                    width,
                    miter_limit: self.number(element.android("strokeMiterLimit"), 4.0)?,
                    line_cap: match self.int(element.android("strokeLineCap"), 0)? { 1 => LineCap::Round, 2 => LineCap::Square, _ => LineCap::Butt },
                    line_join: match self.int(element.android("strokeLineJoin"), 0)? { 1 => LineJoin::Round, 2 => LineJoin::Bevel, _ => LineJoin::Miter },
                    ..Stroke::default()
                };
                if let Some(shader) = fill.shader(opacity) {
                    let paint = Paint { shader, anti_alias: true, ..Paint::default() };
                    canvas.stroke_path(&path, &paint, &stroke, transform, Some(clip));
                }
            }
        }
        Ok(())
    }
}

fn path_data(element: &Element) -> Result<String, String> {
    match element.android("pathData") {
        Some(a) if a.kind == TYPE_STRING => Ok(a.value.clone()),
        Some(_) => Err("path data from resources is not supported".into()),
        None => Ok(String::new()),
    }
}

fn parse_hex(hex: &str) -> Option<Color> {
    let digits: Vec<u8> = hex.chars().map(|c| c.to_digit(16).map(|d| d as u8)).collect::<Option<_>>()?;
    let pair = |i: usize| digits[i] * 16 + digits[i + 1];
    Some(match digits.len() {
        3 => Color::from_rgba8(digits[0] * 17, digits[1] * 17, digits[2] * 17, 255),
        4 => Color::from_rgba8(digits[1] * 17, digits[2] * 17, digits[3] * 17, digits[0] * 17),
        6 => Color::from_rgba8(pair(0), pair(2), pair(4), 255),
        8 => Color::from_rgba8(pair(2), pair(4), pair(6), pair(0)),
        _ => return None,
    })
}

fn fill_path(canvas: &mut Pixmap, path: &Path, fill: &Fill, rule: FillRule, transform: Transform, opacity: f32, clip: Option<&Mask>) {
    if let Some(shader) = fill.shader(opacity) {
        let paint = Paint { shader, anti_alias: true, ..Paint::default() };
        canvas.fill_path(path, &paint, rule, transform, clip);
    }
}

fn fill_rect(canvas: &mut Pixmap, rect: Rect, fill: &Fill, clip: Option<&Mask>) {
    fill_path(canvas, &PathBuilder::from_rect(rect), fill, FillRule::Winding, Transform::identity(), 1.0, clip);
}

fn rounded_rect(rect: Rect, radius: f32) -> Option<Path> {
    if radius <= 0.0 {
        return Some(PathBuilder::from_rect(rect));
    }
    let k = radius * 0.447_715; // 1 - 0.552285: the control point distance from the corner
    let (l, t, r, b) = (rect.left(), rect.top(), rect.right(), rect.bottom());
    let mut pb = PathBuilder::new();
    pb.move_to(l + radius, t);
    pb.line_to(r - radius, t);
    pb.cubic_to(r - k, t, r, t + k, r, t + radius);
    pb.line_to(r, b - radius);
    pb.cubic_to(r, b - k, r - k, b, r - radius, b);
    pb.line_to(l + radius, b);
    pb.cubic_to(l + k, b, l, b - k, l, b - radius);
    pb.line_to(l, t + radius);
    pb.cubic_to(l, t + k, l + k, t, l + radius, t);
    pb.close();
    pb.finish()
}

fn oval_path(rect: Rect) -> Option<Path> {
    PathBuilder::from_oval(rect)
}

fn rounded_mask(width: u32, height: u32, rect: Rect, corner: f32) -> Result<Mask, String> {
    let mut mask = Mask::new(width, height).ok_or("bad icon size")?;
    let path = rounded_rect(rect, rect.width().min(rect.height()) * corner).ok_or("bad icon size")?;
    mask.fill_path(&path, FillRule::Winding, true, Transform::identity());
    Ok(mask)
}

/// Decode a PNG or WebP image to a premultiplied pixmap.
fn decode(bytes: &[u8]) -> Result<Pixmap, String> {
    let (width, height, rgba) = if bytes.starts_with(b"\x89PNG\r\n\x1a\n") {
        // Refuse a declared size over the limits before decoding anything.
        if bytes.len() < 24 || &bytes[12..16] != b"IHDR" {
            return Err("PNG has no header".into());
        }
        let word = |at: usize| u32::from_be_bytes([bytes[at], bytes[at + 1], bytes[at + 2], bytes[at + 3]]);
        check_size(word(16), word(20))?;
        let mut decoder = png::Decoder::new_with_limits(Cursor::new(bytes), png::Limits { bytes: 80 * 1024 * 1024 });
        decoder.set_transformations(png::Transformations::normalize_to_color8());
        let mut reader = decoder.read_info().map_err(|e| format!("PNG: {e}"))?;
        let (w, h) = (reader.info().width, reader.info().height);
        check_size(w, h)?;
        let mut buffer = vec![0; reader.output_buffer_size().ok_or("PNG is too large")?];
        let info = reader.next_frame(&mut buffer).map_err(|e| format!("PNG: {e}"))?;
        buffer.truncate(info.buffer_size());
        let rgba: Vec<u8> = match info.color_type {
            png::ColorType::Rgba => buffer,
            png::ColorType::Rgb => buffer.chunks_exact(3).flat_map(|p| [p[0], p[1], p[2], 255]).collect(),
            png::ColorType::GrayscaleAlpha => buffer.chunks_exact(2).flat_map(|p| [p[0], p[0], p[0], p[1]]).collect(),
            png::ColorType::Grayscale => buffer.iter().flat_map(|&g| [g, g, g, 255]).collect(),
            png::ColorType::Indexed => return Err("PNG palette was not expanded".into()),
        };
        (info.width, info.height, rgba)
    } else if bytes.len() > 12 && &bytes[0..4] == b"RIFF" && &bytes[8..12] == b"WEBP" {
        let mut decoder = image_webp::WebPDecoder::new(Cursor::new(bytes)).map_err(|e| format!("WebP: {e}"))?;
        let (w, h) = decoder.dimensions();
        check_size(w, h)?;
        let mut buffer = vec![0; decoder.output_buffer_size().ok_or("WebP is too large")?];
        decoder.read_image(&mut buffer).map_err(|e| format!("WebP: {e}"))?;
        let rgba = if decoder.has_alpha() { buffer } else { buffer.chunks_exact(3).flat_map(|p| [p[0], p[1], p[2], 255]).collect() };
        (w, h, rgba)
    } else {
        return Err("not a PNG or WebP image".into());
    };
    if rgba.len() != width as usize * height as usize * 4 {
        return Err("image data has the wrong size".into());
    }
    let premultiplied: Vec<u8> = rgba.chunks_exact(4).flat_map(|p| {
        let a = p[3] as u16;
        [(p[0] as u16 * a / 255) as u8, (p[1] as u16 * a / 255) as u8, (p[2] as u16 * a / 255) as u8, p[3]]
    }).collect();
    let size = tiny_skia::IntSize::from_wh(width, height).ok_or("empty image")?;
    Pixmap::from_vec(premultiplied, size).ok_or_else(|| "bad image".into())
}

fn check_size(width: u32, height: u32) -> Result<(), String> {
    if width == 0 || height == 0 || width > MAX_SIDE || height > MAX_SIDE {
        return Err(format!("image size {width}x{height} is outside the limits"));
    }
    Ok(())
}

// Halve with a box filter until within twice the target, then resample.
fn draw_bitmap(canvas: &mut Pixmap, bitmap: &Pixmap, rect: Rect) {
    let mut source = bitmap.clone();
    while source.width() >= 2 && source.height() >= 2
        && source.width() as f32 > rect.width() * 2.0 && source.height() as f32 > rect.height() * 2.0 {
        source = halve(&source);
    }
    let transform = Transform::from_row(rect.width() / source.width() as f32, 0.0, 0.0,
                                        rect.height() / source.height() as f32, rect.x(), rect.y());
    let paint = PixmapPaint { quality: FilterQuality::Bicubic, ..PixmapPaint::default() };
    canvas.draw_pixmap(0, 0, source.as_ref(), &paint, transform, None);
}

fn halve(source: &Pixmap) -> Pixmap {
    let (w, h) = (source.width() / 2, source.height() / 2);
    let mut out = Pixmap::new(w, h).expect("non-empty");
    let src = source.data();
    let stride = source.width() as usize * 4;
    let dst = out.data_mut();
    for y in 0..h as usize {
        for x in 0..w as usize {
            for c in 0..4 {
                let at = |dx: usize, dy: usize| src[(y * 2 + dy) * stride + (x * 2 + dx) * 4 + c] as u16;
                dst[(y * w as usize + x) * 4 + c] = ((at(0, 0) + at(1, 0) + at(0, 1) + at(1, 1) + 2) / 4) as u8;
            }
        }
    }
    out
}

/// The two most common distinct colours of the visible pixels.
fn dominant_colors(image: &Pixmap) -> Option<(Color, Color)> {
    let mut buckets = vec![(0u32, [0u64; 3]); 4096];
    for p in image.pixels() {
        if p.alpha() < 160 {
            continue;
        }
        let c = p.demultiply();
        let (r, g, b) = (c.red(), c.green(), c.blue());
        let index = ((r as usize >> 4) << 8) | ((g as usize >> 4) << 4) | (b as usize >> 4);
        let bucket = &mut buckets[index];
        bucket.0 += 1;
        bucket.1[0] += r as u64;
        bucket.1[1] += g as u64;
        bucket.1[2] += b as u64;
    }
    let mut ranked: Vec<(u32, [f32; 3])> = buckets.iter().filter(|b| b.0 > 0)
        .map(|(n, sum)| (*n, [sum[0] as f32 / *n as f32, sum[1] as f32 / *n as f32, sum[2] as f32 / *n as f32]))
        .collect();
    ranked.sort_by(|a, b| b.0.cmp(&a.0));
    let first = ranked.first()?.1;
    let distance = |a: [f32; 3], b: [f32; 3]| ((a[0] - b[0]).powi(2) + (a[1] - b[1]).powi(2) + (a[2] - b[2]).powi(2)).sqrt();
    let second = ranked.iter().map(|b| b.1).find(|c| distance(*c, first) > 80.0)
        .unwrap_or([first[0] * 0.55, first[1] * 0.55, first[2] * 0.55]);
    let color = |c: [f32; 3]| Color::from_rgba8(c[0] as u8, c[1] as u8, c[2] as u8, 255);
    Some((color(first), color(second)))
}

// Backgrounds are darkened slightly so the icon stands out.
fn shade(color: Color, amount: f32) -> Color {
    let k = 1.0 - amount;
    Color::from_rgba(color.red() * k, color.green() * k, color.blue() * k, 1.0).unwrap_or(color)
}

fn hex(color: Color) -> String {
    let c = color.to_color_u8();
    format!("#{:02x}{:02x}{:02x}", c.red(), c.green(), c.blue())
}

// Colours for an app without a usable icon, derived from its package name.
fn package_colors(package: &str) -> (Color, Color) {
    let mut hash: u32 = 0x811c9dc5;
    for byte in package.bytes() {
        hash = (hash ^ byte as u32).wrapping_mul(0x01000193);
    }
    let hue = (hash % 360) as f32;
    (hsv(hue, 0.55, 0.62), hsv((hue + 35.0) % 360.0, 0.65, 0.30))
}

fn hsv(h: f32, s: f32, v: f32) -> Color {
    let c = v * s;
    let x = c * (1.0 - ((h / 60.0) % 2.0 - 1.0).abs());
    let m = v - c;
    let (r, g, b) = match (h / 60.0) as u32 {
        0 => (c, x, 0.0), 1 => (x, c, 0.0), 2 => (0.0, c, x), 3 => (0.0, x, c), 4 => (x, 0.0, c), _ => (c, 0.0, x),
    };
    Color::from_rgba(r + m, g + m, b + m, 1.0).unwrap_or(Color::BLACK)
}

fn generic_icon(top: Color) -> Result<Pixmap, String> {
    let size = ICON as f32;
    let mut icon = Pixmap::new(ICON, ICON).ok_or("bad icon size")?;
    let square = Rect::from_xywh(size * 0.08, size * 0.08, size * 0.84, size * 0.84).ok_or("bad icon size")?;
    let light = Color::from_rgba(top.red() * 0.5 + 0.5, top.green() * 0.5 + 0.5, top.blue() * 0.5 + 0.5, 1.0).unwrap_or(Color::WHITE);
    fill_path(&mut icon, &rounded_rect(square, size * 0.18).ok_or("bad icon")?, &Fill::Solid(light),
              FillRule::Winding, Transform::identity(), 1.0, None);
    let mut pb = PathBuilder::new();
    pb.move_to(size * 0.40, size * 0.32);
    pb.line_to(size * 0.70, size * 0.50);
    pb.line_to(size * 0.40, size * 0.68);
    pb.close();
    fill_path(&mut icon, &pb.finish().ok_or("bad icon")?, &Fill::Solid(shade(top, 0.3)),
              FillRule::Winding, Transform::identity(), 1.0, None);
    Ok(icon)
}

struct Picked {
    image: Pixmap,
    source: String,
    kind: &'static str,
}

fn render(resources: &Resources, archives: Archives, id: u32, request: Config, width: u32, height: u32)
          -> (Result<Pixmap, String>, Archives, &'static str, String) {
    let source = resources.value(id, &request)
        .and_then(|found| found.string).unwrap_or_else(|| format!("0x{id:08x}"));
    let mut ctx = Ctx { resources, archives, request, depth: 0, elements: 0, kind: "unknown" };
    let result = (|| {
        let mut canvas = Pixmap::new(width, height).ok_or("bad size")?;
        let rect = Rect::from_xywh(0.0, 0.0, width as f32, height as f32).ok_or("bad size")?;
        let dp = width as f32 / 48.0;
        ctx.draw_value(Val { kind: TYPE_REFERENCE, data: id, text: None, archive: None }, &mut canvas, rect, dp)?;
        if canvas.pixels().iter().all(|p| p.alpha() == 0) {
            return Err("the drawable is empty".into());
        }
        Ok(canvas)
    })();
    let kind = if ctx.kind == "unknown" { "drawable" } else { ctx.kind };
    (result, ctx.archives, kind, source)
}

fn pick(resources: &Resources, archives: &mut Archives, ids: &[u32], width: u32, height: u32, notes: &mut Vec<String>)
        -> Option<Picked> {
    // The newest SDK first (adaptive icons), then the pre-adaptive bitmap.
    let requests = [Config { density: 640, ..Config::any_device() },
                    Config { density: 640, sdk_version: 25, ..Config::default() }];
    let mut tried: Vec<String> = Vec::new();
    for &id in ids {
        for request in &requests {
            let taken = std::mem::replace(archives, Archives { open: Vec::new(), budget: 0 });
            let (result, back, kind, source) = render(resources, taken, id, *request, width, height);
            *archives = back;
            if tried.contains(&source) {
                continue;
            }
            tried.push(source.clone());
            match result {
                Ok(image) => return Some(Picked { image, source, kind }),
                Err(e) => notes.push(format!("{source}: {e}")),
            }
        }
    }
    None
}

fn gradient_canvas(width: u32, height: u32, top: Color, bottom: Color, diagonal: bool) -> Result<Pixmap, String> {
    let mut canvas = Pixmap::new(width, height).ok_or("bad size")?;
    let (w, h) = (width as f32, height as f32);
    let end = if diagonal { (w, h) } else { (0.0, h) };
    let fill = Fill::Linear { start: (0.0, 0.0), end, stops: vec![(0.0, top), (1.0, bottom)], mode: SpreadMode::Pad };
    let rect = Rect::from_xywh(0.0, 0.0, w, h).ok_or("bad size")?;
    fill_rect(&mut canvas, rect, &fill, None);
    Ok(canvas)
}

fn place(canvas: &mut Pixmap, image: &Pixmap, rect: Rect) {
    draw_bitmap(canvas, image, rect);
}

fn fit(width: f32, height: f32, image_w: f32, image_h: f32, fraction: f32) -> Rect {
    let scale = (width * fraction / image_w).min(height * fraction / image_h);
    let (w, h) = (image_w * scale, image_h * scale);
    Rect::from_xywh((width - w) / 2.0, (height - h) / 2.0, w, h).expect("positive size")
}

fn save(canvas: &Pixmap, folder: &FsPath, name: &str) -> Result<(), String> {
    let bytes = canvas.encode_png().map_err(|e| format!("{name}: {e}"))?;
    std::fs::write(folder.join(name), bytes).map_err(|e| format!("{name}: {e}"))
}

/// Render every file of FILES into `folder` and return a JSON report.
pub fn write_set(resources: &Resources, candidates: &Candidates, package: &str, folder: &FsPath)
                 -> Result<String, String> {
    let mut archives = Archives::new(resources.archives());
    let mut notes = Vec::new();
    let icon = pick(resources, &mut archives, &candidates.icons, ICON, ICON, &mut notes);
    let banner = pick(resources, &mut archives, &candidates.banners, 640, 360, &mut notes);
    let (icon_image, colors) = match &icon {
        Some(picked) => {
            let colors = dominant_colors(&picked.image).unwrap_or_else(|| package_colors(package));
            (picked.image.clone(), colors)
        }
        None => {
            let colors = package_colors(package);
            (generic_icon(colors.0)?, colors)
        }
    };
    let (top, bottom) = (shade(colors.0, 0.25), shade(colors.1, 0.35));
    save(&icon_image, folder, "icon.png")?;
    let mut logo = Pixmap::new(400, 400).ok_or("bad size")?;
    place(&mut logo, &icon_image, Rect::from_xywh(0.0, 0.0, 400.0, 400.0).unwrap());
    save(&logo, folder, "logo.png")?;
    let mut portrait = gradient_canvas(600, 900, top, bottom, false)?;
    place(&mut portrait, &icon_image, Rect::from_xywh(120.0, 270.0, 360.0, 360.0).unwrap());
    save(&portrait, folder, "portrait.png")?;
    let horizontal = match &banner {
        Some(picked) => {
            let (btop, bbottom) = dominant_colors(&picked.image).map(|(a, b)| (shade(a, 0.25), shade(b, 0.35)))
                .unwrap_or((top, bottom));
            let mut canvas = gradient_canvas(920, 430, btop, bbottom, false)?;
            let rect = fit(920.0, 430.0, picked.image.width() as f32, picked.image.height() as f32, 1.0);
            place(&mut canvas, &picked.image, rect);
            canvas
        }
        None => {
            let mut canvas = gradient_canvas(920, 430, top, bottom, false)?;
            place(&mut canvas, &icon_image, Rect::from_xywh(331.0, 86.0, 258.0, 258.0).unwrap());
            canvas
        }
    };
    save(&horizontal, folder, "horizontal.png")?;
    save(&gradient_canvas(1920, 620, top, bottom, true)?, folder, "hero.png")?;
    let source = |p: &Option<Picked>| crate::json_string(p.as_ref().map(|p| p.source.as_str()));
    let note_list: Vec<String> = notes.iter().take(20).map(|n| crate::json_string(Some(n))).collect();
    Ok(format!(
        "{{\"icon\": {}, \"icon_type\": {}, \"banner\": {}, \"colors\": [{}, {}], \"notes\": [{}]}}",
        source(&icon),
        crate::json_string(Some(icon.as_ref().map_or("generic", |p| p.kind))),
        source(&banner),
        crate::json_string(Some(&hex(colors.0))), crate::json_string(Some(&hex(colors.1))),
        note_list.join(", ")))
}
