"""OpenCV helpers for SDR projects. Frames are BGR, layers straight BGRA, masks uint8."""
import math

import cv2 as cv
import numpy as np


def ease(t):
    t = min(1., max(0., t))
    return t*t*(3-2*t)


def fade(t, start, end, duration=.13):
    """Opacity of a cue, with smooth fades both ways. Times are in seconds."""
    if not start < end or not duration > 0:
        raise ValueError("Use an increasing cue interval and a positive fade duration")
    return ease((t-start)/duration)*ease((end-t)/duration)


def _check(image, channels):
    if (image.dtype != np.uint8 or image.ndim != 3
            or image.shape[2] != channels or not image.size):
        raise ValueError(f"Expected nonempty {channels}-channel uint8 pixels")


def over(frame, layer, x=0, y=0, opacity=1.):
    """Composite a straight-alpha layer into frame. Clip all four edges."""
    _check(frame, 3)
    _check(layer, 4)
    if not 0 <= opacity <= 1:
        raise ValueError("Opacity must be between 0 and 1")
    h, w = layer.shape[:2]
    x, y = round(x), round(y)
    left, top = max(0, x), max(0, y)
    right, bottom = min(frame.shape[1], x+w), min(frame.shape[0], y+h)
    if right <= left or bottom <= top or not opacity:
        return
    cut = layer[top-y:bottom-y, left-x:right-x]
    alpha = cut[:, :, 3:4].astype('float32')*(opacity/255)
    dest = frame[top:bottom, left:right]
    dest[:] = dest + (cut[:, :, :3].astype('float32') - dest)*alpha


def dim(frame, center, sigma, opacity, *, color=(17, 25, 20)):
    """Darken a horizontal caption band in place. Center and falloff in pixels; RGB."""
    _check(frame, 3)
    if not 0 <= opacity <= 1 or not sigma > 0:
        raise ValueError("Check dimming opacity and falloff")
    y = np.arange(frame.shape[0], dtype="float32")
    grad = np.exp(-.5*((y-center)/sigma)**2)[:, None, None]
    frame[:] = frame*(1-opacity*grad) + np.array(color[::-1], np.float32)*opacity*grad


def zoom(frame, scale, center=None):
    """Zoom around a source pixel, preserving size and bit depth."""
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("Scale must be positive")
    if scale == 1:
        return frame.copy()
    h, w = frame.shape[:2]
    anchor = (w/2, h/2) if center is None else center
    matrix = cv.getRotationMatrix2D(anchor, 0, scale)
    return cv.warpAffine(frame, matrix, (w, h), flags=cv.INTER_CUBIC,
                         borderMode=cv.BORDER_REPLICATE)


def isolate(frame, other, *, person, keep=None, strength=1.):
    """Desaturate other holds, protecting the climber and any usable features.

    Masks are aligned with frame; 255 means fully selected. Never use color
    alone to infer whether a hold is on route. Returns a fresh frame.
    """
    _check(frame, 3)
    if not 0 <= strength <= 1:
        raise ValueError("Strength must be between 0 and 1")
    for mask in (other, person) if keep is None else (other, person, keep):
        if mask.dtype != np.uint8 or mask.shape != frame.shape[:2]:
            raise ValueError("Expected aligned single-channel uint8 masks")
    weight = other.astype('float32')*(strength/255)*(1-person.astype('float32')/255)
    if keep is not None:
        weight *= 1-keep.astype('float32')/255
    neutral = cv.cvtColor(frame, cv.COLOR_BGR2GRAY).astype('float32')
    return np.rint(frame + (neutral[:, :, None]-frame)*weight[:, :, None]).astype('uint8')


def chalk(frame, points, color, *, width=3, opacity=1., progress=1., seed=42, shadow=True):
    """Draw a progressively revealed chalk stroke in place. The pen color is RGB."""
    _check(frame, 3)
    if not 0 <= progress <= 1 or not 0 <= opacity <= 1 or type(width) is not int or width < 1:
        raise ValueError("Check stroke progress, opacity and width")
    if not progress or not opacity:
        return
    p = np.asarray(points, dtype='float32')
    if p.ndim != 2 or p.shape[1] != 2 or len(p) < 2 or not np.isfinite(p).all():
        raise ValueError("Provide two or more finite (x, y) points")
    lengths = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    length = lengths[-1]
    if length < 1:
        return
    # Sample the entire path before revealing it, so the jitter does not move.
    distance = np.linspace(0, length, max(2, int(length//2.8)))
    path = np.stack([np.interp(distance, lengths, p[:, i]) for i in (0, 1)], 1)
    rng = np.random.default_rng(seed)
    path += rng.normal(0, .43, path.shape)
    pad = max(8, width+3)
    origin = np.floor(path.min(axis=0)-pad).astype(int)
    w, h = np.ceil(path.max(axis=0)-origin+pad).astype(int)
    visible = path[:max(2, round(len(path)*progress))]
    local = np.round((visible-origin)*4).astype('int32')
    ink = np.zeros((h, w, 4), np.uint8)
    if shadow:
        cv.polylines(ink, [local+np.int32([0, 4])], False, (25, 29, 13, 178),
                     width+3, cv.LINE_AA, 2)
    cv.polylines(ink, [local], False, (*color[::-1], 255), width, cv.LINE_AA, 2)
    ink[:, :, 3] = np.clip(ink[:, :, 3]*rng.uniform(.66, 1.30, (h, w)), 0, 255)
    over(frame, ink, *origin, opacity)


def ring(frame, x, y, rx, ry, color, *, tilt=0., **stroke):
    """Mark a hold with a hand-drawn ellipse; tilt in radians, radii in pixels."""
    angles = np.linspace(-2.2, 4.57, 90)
    u = np.cos(angles)*rx*(1+.024*np.sin(angles*5))
    v = np.sin(angles)*ry
    co, si = math.cos(tilt), math.sin(tilt)
    points = np.stack((x+u*co-v*si, y+u*si+v*co), axis=1)
    chalk(frame, points, color, **stroke)
