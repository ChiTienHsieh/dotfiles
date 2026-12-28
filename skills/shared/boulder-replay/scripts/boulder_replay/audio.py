"""Operations on float PCM arrays. All times are in seconds, gains in dB."""
import numpy as np


def mix_into(dest, clip, *, at=0., start=0., end=None, gain=0., rate=48000):
    """Add a mono or multichannel slice in place. Return the number of samples per channel.

    Gain can be constant or a sequence of (seconds from the start of this slice, dB).
    Interpolate in dB. Do not normalize or limit individual stems.
    """
    if (dest.ndim not in (1, 2) or dest.shape[1:] != clip.shape[1:]
            or dest.dtype.kind != 'f' or clip.dtype.kind != 'f'):
        raise ValueError("Use floating point PCM arrays with matching channels")
    if not (np.isfinite([at, start, rate]).all() and rate > 0 and at >= 0 and start >= 0):
        raise ValueError("Invalid placement, source start or sample rate")
    i, j = round(at*rate), round(start*rate)
    stop = len(clip) if end is None else round(end*rate)
    if not j < stop <= len(clip) or i >= len(dest):
        raise ValueError("Source slice or placement outside track")
    count = min(stop-j, len(dest)-i)
    if np.isscalar(gain):
        if not np.isfinite(gain):
            raise ValueError("Invalid gain")
        scale = 10.**(gain/20.)
    else:
        curve = np.asarray(gain, dtype=float)
        if (curve.ndim != 2 or curve.shape[1] != 2 or not len(curve)
                or not np.isfinite(curve).all() or curve[0, 0] < 0
                or np.any(np.diff(curve[:, 0]) <= 0)):
            raise ValueError("Use increasing (seconds, dB) points")
        db = np.interp(np.arange(count)/rate, *curve.T)
        scale = (10.**(db/20.)).astype(dest.dtype)
        if dest.ndim == 2:
            scale = scale[:, None]
    dest[i:i+count] += clip[j:j+count]*scale
    return count


def alignment(reference, actual):
    """Return (lag in samples, normalized correlation) for one channel of a cue.

    Positive means actual is late. Compare like-for-like, non-silent windows
    at the same sample rate. A weak match is not evidence of sync.
    """
    from scipy.signal import correlate

    x, y = (np.asarray(a, dtype=np.float64) for a in (reference, actual))
    if x.ndim != 1 or x.shape != y.shape or len(x) < 2:
        raise ValueError("Supply two equal-length mono excerpts")
    x, y = x-x.mean(), y-y.mean()
    norm = np.linalg.norm(x)*np.linalg.norm(y)
    if not np.isfinite(norm) or not norm:
        raise ValueError("Cannot align silent, constant or non-finite signals")
    corr = correlate(y, x, mode="full", method="fft")
    peak = int(np.argmax(corr))
    return peak - len(x) + 1, float(corr[peak]/norm)


def _channels(clip, rate):
    """Use one linked gain per sample, even for a stereo recording."""
    if (clip.ndim not in (1, 2) or not clip.size or clip.dtype.kind != "f"
            or not np.isfinite(clip).all() or type(rate) is not int or rate < 1000):
        raise ValueError("Expected finite floating point PCM and a sample rate in Hz")
    return clip.reshape(len(clip), -1)


def voice(clip, *, rate=48000):
    """Optional gym-speech preset. Cut rumble, lift presence, narrow the stereo image."""
    from scipy.signal import butter, sosfilt

    channels = _channels(clip, rate)
    if rate <= 8200:
        raise ValueError("The speech preset needs a sample rate above 8200 Hz")

    def filtered(samples, hz, kind):
        sos = butter(2, hz, btype=kind, fs=rate, output="sos")
        return sosfilt(sos, samples, axis=0).astype(clip.dtype)

    x = filtered(channels, 125, "highpass")
    x += .3*filtered(x, [1000, 4100], "bandpass")
    return (.7*x + .3*x.mean(axis=1, keepdims=True)).reshape(clip.shape)


def compress(clip, threshold, ratio, *, window_ms=60, rate=48000):
    """Reduce loud passages above a dBFS threshold using linked moving RMS."""
    from scipy.ndimage import uniform_filter1d

    x = _channels(clip, rate)
    if (not np.isfinite([threshold, ratio, window_ms]).all() or ratio < 1
            or window_ms < 1 or threshold > 0):
        raise ValueError("Check compression threshold, ratio and window")
    power = uniform_filter1d(np.mean(x*x, axis=1), round(rate*window_ms/1000))
    rms = np.sqrt(np.maximum(power, 1e-10))
    gain = np.minimum(1, (10.**(threshold/20.)/rms)**(1-1/ratio))
    return (x*uniform_filter1d(gain, round(rate*.023))[:, None]).reshape(clip.shape)


def limit(clip, *, ceiling=-2., rate=48000):
    """Leave sample peak headroom before encoding; check true peaks after AAC."""
    from scipy.ndimage import maximum_filter1d, uniform_filter1d

    x = _channels(clip, rate)
    if not np.isfinite(ceiling) or ceiling > 0:
        raise ValueError("Use a finite ceiling no greater than 0 dBFS")
    peak = maximum_filter1d(np.max(abs(x), axis=1), round(rate*.052))
    gain = np.minimum(1, 10.**(ceiling/20.)/np.maximum(peak, .001))
    return (x*uniform_filter1d(gain, round(rate*.023))[:, None]).reshape(clip.shape)
