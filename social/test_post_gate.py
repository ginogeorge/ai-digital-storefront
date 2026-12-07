"""Tests for post_gate.py. No network, no files. Run from the repo root:
    python -m unittest discover -s social -p "test_*.py"
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import post_gate as G

NOW = dt.datetime(2026, 12, 4, 15, 0, tzinfo=dt.timezone.utc)      # a Friday
LATER = NOW + dt.timedelta(days=3)                                   # Monday 2026-12-07


def fake_ctx(img=None, product=None, url=200, existing=(), approval=True, channel="chan-1"):
    img = img or dict(w=1080, h=1350, bytes=300_000, err=None)
    product = {"status": "live", "ai": False} if product is None else product
    return G.Ctx(NOW, image_info=lambda p: img, product=lambda i: product, url_status=lambda u: url,
                 channel_id=lambda plat: channel, existing=list(existing), approval=lambda week: approval)


def ig(**kw):
    p = dict(platform="instagram", when=LATER, content="A calm routine for school mornings. #routine #kids",
             title="Post 1", image="a_IG.jpg", link="https://shop.example.com/products/prod-1001",
             product_id="prod-1001", alt="Printable chart preview")
    p.update(kw)
    return p


def pin(**kw):
    p = dict(platform="pinterest", when=LATER, content="Twelve illustrated steps for bath time.",
             title="Bath Time Visual Routine Cards", media="https://cdn.example.com/x/img_1.jpg",
             link="https://shop.example.com/products/prod-2002?utm_source=pinterest",
             product_id="prod-2002", alt=None)
    p.update(kw)
    return p


def run(post, ctx, others=()):
    res = G.run_gate([post, *others], ctx)
    return {c.name: c for c in res[id(post)]}


def failed(r):
    return [c.name for c in r.values() if c.status == G.FAIL]


GOOD_REEL = dict(codec="h264", container="mov,mp4,m4a,3gp,3g2,mj2", pix_fmt="yuv420p", w=1080, h=1920,
                 duration=14.5, bytes=2_400_000, first_frame_std=40.0, err=None)
GOOD_PIN = dict(GOOD_REEL, w=1000, h=1500, bytes=1_900_000)


def vctx(info, **kw):
    c = fake_ctx(**kw)
    c.video_info = lambda p: info
    return c


def reel(**kw):
    return ig(video="r.mp4", image=None, **kw)


def vpin(**kw):
    return pin(video="p.mp4", media=None, **kw)


class Video(unittest.TestCase):
    def test_good_reel_and_pin_pass(self):
        for post, info in ((reel(), GOOD_REEL), (vpin(), GOOD_PIN)):
            r = run(post, vctx(info))
            self.assertEqual(failed(r), [])
            self.assertNotIn("image-aspect", r)          # video posts do not use the image rules

    def test_reel_9_16_is_not_judged_by_image_rules(self):
        self.assertEqual(run(reel(), vctx(GOOD_REEL))["video-aspect"].status, G.PASS)   # 0.5625 < image floor 0.8

    def test_wrong_aspect_fails(self):
        self.assertEqual(run(reel(), vctx(dict(GOOD_REEL, w=1080, h=1350)))["video-aspect"].status, G.FAIL)
        self.assertEqual(run(vpin(), vctx(dict(GOOD_PIN, w=1080, h=1920)))["video-aspect"].status, G.FAIL)

    def test_duration_limits(self):
        self.assertEqual(run(vpin(), vctx(dict(GOOD_PIN, duration=16)))["video-duration"].status, G.FAIL)
        self.assertEqual(run(vpin(), vctx(dict(GOOD_PIN, duration=4)))["video-duration"].status, G.FAIL)
        self.assertEqual(run(reel(), vctx(dict(GOOD_REEL, duration=60)))["video-duration"].status, G.PASS)
        self.assertEqual(run(reel(), vctx(dict(GOOD_REEL, duration=91)))["video-duration"].status, G.FAIL)
        self.assertEqual(run(reel(), vctx(dict(GOOD_REEL, duration=2)))["video-duration"].status, G.FAIL)

    def test_codec_and_size(self):
        self.assertEqual(run(reel(), vctx(dict(GOOD_REEL, codec="hevc")))["video-codec"].status, G.FAIL)
        self.assertEqual(run(reel(), vctx(dict(GOOD_REEL, container="matroska,webm")))["video-codec"].status, G.FAIL)
        self.assertEqual(run(reel(), vctx(dict(GOOD_REEL, bytes=101 * 1048576)))["video-size"].status, G.FAIL)

    def test_blank_first_frame_fails(self):
        self.assertEqual(run(reel(), vctx(dict(GOOD_REEL, first_frame_std=0.5)))["video-first-frame"].status, G.FAIL)
        self.assertEqual(run(reel(), vctx(dict(GOOD_REEL, first_frame_std=None)))["video-first-frame"].status, G.WARN)

    def test_unreadable_video_fails(self):
        self.assertEqual(run(reel(), vctx(dict(err="video file missing: r.mp4")))["video"].status, G.FAIL)

    def test_gif_fallback_has_its_own_rules(self):
        gif = pin(gif="p.gif", media=None)
        ok = fake_ctx(img=dict(w=540, h=810, bytes=2_000_000, err=None))
        r = run(gif, ok)
        self.assertEqual((r["gif-aspect"].status, r["gif-size"].status), (G.PASS, G.PASS))   # 540 wide is fine for a GIF
        bad = fake_ctx(img=dict(w=540, h=540, bytes=2_000_000, err=None))
        self.assertEqual(run(gif, bad)["gif-aspect"].status, G.FAIL)

    def test_same_video_twice_is_a_duplicate(self):
        a, b = reel(), reel(when=LATER + dt.timedelta(days=2), product_id="prod-9999")
        res = G.run_gate([a, b], vctx(GOOD_REEL))
        self.assertTrue(any(c.name == "no-duplicate" for c in G.failures(res[id(b)])))


class Gate(unittest.TestCase):
    def test_good_instagram_post_passes(self):
        self.assertEqual(failed(run(ig(), fake_ctx())), [])

    def test_price_in_text_fails(self):
        for txt in ("Only $4.99 today", "now 4.99 USD", "20% off this week", "great price"):
            self.assertEqual(run(ig(content=txt), fake_ctx())["no-price"].status, G.FAIL, txt)

    def test_banned_words_fail(self):
        for txt in ("helps cure anxiety", "to treat ADHD", "diagnose early", "clinically proven",
                    "therapist-designed", "a Bluey chart"):
            self.assertEqual(run(ig(content=txt), fake_ctx())["banned-words"].status, G.FAIL, txt)
        self.assertEqual(run(ig(content="a calm story about brushing"), fake_ctx())["banned-words"].status, G.PASS)

    def test_wrong_aspect_fails(self):
        wide = fake_ctx(img=dict(w=2000, h=900, bytes=1, err=None))
        self.assertEqual(run(ig(), wide)["image-aspect"].status, G.FAIL)          # 2.22 > 1.91
        tall = fake_ctx(img=dict(w=1000, h=3000, bytes=1, err=None))
        self.assertEqual(run(pin(), tall)["image-aspect"].status, G.FAIL)         # 0.33 < 0.5

    def test_width_and_size_limits(self):
        small = fake_ctx(img=dict(w=800, h=1000, bytes=1, err=None))
        self.assertEqual(run(ig(), small)["image-aspect"].status, G.FAIL)         # needs 1080
        big = fake_ctx(img=dict(w=1080, h=1350, bytes=9 * 1048576, err=None))
        self.assertEqual(run(ig(), big)["image-size"].status, G.FAIL)

    def test_pinterest_prefers_2_3(self):
        sq = fake_ctx(img=dict(w=1200, h=1200, bytes=1, err=None))
        self.assertEqual(run(pin(), sq)["image-aspect"].status, G.WARN)
        good = fake_ctx(img=dict(w=1000, h=1500, bytes=1, err=None))
        self.assertEqual(run(pin(), good)["image-aspect"].status, G.PASS)

    def test_missing_image_fails(self):
        r = run(ig(), fake_ctx(img=dict(err="image file missing: a_IG.jpg")))
        self.assertEqual(r["image"].status, G.FAIL)

    def test_past_or_too_soon_date_fails(self):
        self.assertEqual(run(ig(when=NOW - dt.timedelta(hours=1)), fake_ctx())["schedule-future"].status, G.FAIL)
        self.assertEqual(run(ig(when=NOW + dt.timedelta(minutes=20)), fake_ctx())["schedule-future"].status, G.FAIL)
        self.assertEqual(run(ig(when=NOW + dt.timedelta(minutes=40)), fake_ctx())["schedule-future"].status, G.PASS)

    def test_inactive_product_fails(self):
        r = run(ig(), fake_ctx(product={"status": "draft", "ai": False}))
        self.assertEqual(r["product"].status, G.FAIL)

    def test_link_checks(self):
        self.assertEqual(run(ig(), fake_ctx(url=404))["link"].status, G.FAIL)
        self.assertEqual(run(ig(), fake_ctx(url=403))["link"].status, G.WARN)     # storefronts often block bots
        self.assertEqual(run(ig(), fake_ctx(url=None))["link"].status, G.WARN)

    def test_ai_disclosure(self):
        ai = {"status": "live", "ai": True}
        self.assertEqual(run(ig(), fake_ctx(product=ai))["ai-disclosure"].status, G.FAIL)
        ok = ig(content="Art made with an AI image generator. #routine")
        self.assertEqual(run(ok, fake_ctx(product=ai))["ai-disclosure"].status, G.PASS)
        self.assertEqual(run(ok, fake_ctx())["ai-disclosure"].status, G.WARN)     # reverse = warning only

    def test_instagram_limits(self):
        self.assertEqual(run(ig(content="x " + " ".join(f"#t{i}" for i in range(31))), fake_ctx())["length"].status, G.FAIL)
        self.assertEqual(run(ig(content="a" * 2201), fake_ctx())["length"].status, G.FAIL)

    def test_pinterest_limits(self):
        self.assertEqual(run(pin(title="t" * 101), fake_ctx())["length"].status, G.FAIL)
        self.assertEqual(run(pin(content="d" * 501), fake_ctx())["length"].status, G.FAIL)

    def test_alt_text(self):
        self.assertEqual(run(ig(alt=""), fake_ctx())["alt-text"].status, G.FAIL)
        self.assertEqual(run(ig(alt=None), fake_ctx())["alt-text"].status, G.SKIP)

    def test_duplicate_product_same_channel_within_7_days(self):
        ex = [dict(platform="instagram", when=LATER + dt.timedelta(days=2), blob="prod-1001 other.jpg")]
        self.assertEqual(run(ig(), fake_ctx(existing=ex))["no-duplicate"].status, G.FAIL)
        far = [dict(platform="instagram", when=LATER + dt.timedelta(days=9), blob="prod-1001")]
        self.assertEqual(run(ig(), fake_ctx(existing=far))["no-duplicate"].status, G.PASS)
        other = [dict(platform="facebook", when=LATER, blob="prod-1001")]
        self.assertEqual(run(ig(), fake_ctx(existing=other))["no-duplicate"].status, G.PASS)

    def test_similar_product_id_is_not_a_duplicate(self):
        ex = [dict(platform="instagram", when=LATER + dt.timedelta(days=1), blob="prod-10010 x.jpg")]
        self.assertEqual(run(ig(), fake_ctx(existing=ex))["no-duplicate"].status, G.PASS)

    def test_pinterest_same_product_ok_same_image_not(self):
        a, b = pin(), pin(media="https://cdn.example.com/x/img_2.jpg", when=LATER + dt.timedelta(days=1))
        res = G.run_gate([a, b], fake_ctx())
        self.assertFalse(G.failures(res[id(b)]))
        c = pin(when=LATER + dt.timedelta(days=2))   # same image as a
        res = G.run_gate([a, c], fake_ctx())
        self.assertTrue(any(x.name == "no-duplicate" for x in G.failures(res[id(c)])))

    def test_per_day_caps(self):
        pins = [pin(media=f"https://cdn.example.com/x/img_{i}.jpg", when=LATER + dt.timedelta(minutes=i)) for i in range(6)]
        res = G.run_gate(pins, fake_ctx())
        self.assertEqual(len([p for p in pins if G.failures(res[id(p)])]), 1)          # the 6th pin that day
        two_ig = [ig(image="a.jpg", product_id="prod-1111", content="x #a"),
                  ig(image="b.jpg", product_id="prod-2222", content="y #a", when=LATER + dt.timedelta(hours=2))]
        res = G.run_gate(two_ig, fake_ctx())
        self.assertEqual(sum(1 for p in two_ig if G.failures(res[id(p)])), 1)          # max 1 IG post a day

    def test_failed_posts_do_not_use_up_the_daily_cap(self):
        bad = ig(image="a.jpg", content="only $5", product_id="prod-1111")
        good = ig(image="b.jpg", product_id="prod-2222", when=LATER + dt.timedelta(hours=2))
        res = G.run_gate([bad, good], fake_ctx())
        self.assertTrue(G.failures(res[id(bad)]))
        self.assertFalse(G.failures(res[id(good)]))


class ChannelAndApproval(unittest.TestCase):
    def test_unknown_platform_is_refused_without_crashing(self):
        r = run(ig(platform="myspace"), fake_ctx())
        self.assertEqual(list(r), ["channel"])
        self.assertEqual(r["channel"].status, G.FAIL)

    def test_missing_channel_fails(self):
        self.assertEqual(run(ig(), fake_ctx(channel=None))["channel"].status, G.FAIL)

    def test_weekly_approval_required_for_instagram_and_facebook(self):
        self.assertEqual(run(ig(), fake_ctx(approval=False))["approval"].status, G.FAIL)
        self.assertEqual(run(ig(platform="facebook", image="f.jpg"), fake_ctx(approval=False))["approval"].status, G.FAIL)
        self.assertEqual(run(ig(), fake_ctx(approval=True))["approval"].status, G.PASS)

    def test_approval_is_looked_up_by_monday_of_the_posts_week(self):
        seen = []
        ctx = fake_ctx()
        ctx.approval = lambda week: seen.append(week) or True
        run(ig(when=dt.datetime(2026, 12, 10, 15, 0, tzinfo=dt.timezone.utc)), ctx)    # a Thursday
        self.assertEqual(seen, ["2026-12-07"])
        self.assertEqual(G.week_start("2026-12-06"), "2026-11-30")                        # Sunday belongs to the prior week

    def test_pinterest_uses_standing_approval(self):
        self.assertEqual(run(pin(), fake_ctx(approval=False))["approval"].status, G.SKIP)

    def test_default_ctx_is_fail_closed(self):
        ctx = G.Ctx(NOW, image_info=lambda p: dict(w=1080, h=1350, bytes=1, err=None),
                    product=lambda i: {"status": "live", "ai": False}, url_status=lambda u: 200)
        self.assertEqual(run(ig(), ctx)["approval"].status, G.FAIL)


class ImageProbe(unittest.TestCase):
    @staticmethod
    def png(w, h):
        return (b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR" + w.to_bytes(4, "big") + h.to_bytes(4, "big")
                + b"\x08\x02\x00\x00\x00")

    @staticmethod
    def jpeg(w, h):
        app0 = b"\xff\xe0" + (16).to_bytes(2, "big") + b"JFIF\x00" + b"\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        sof = b"\xff\xc0" + (11).to_bytes(2, "big") + b"\x08" + h.to_bytes(2, "big") + w.to_bytes(2, "big") + b"\x01\x01\x11\x00"
        return b"\xff\xd8" + app0 + sof + b"\xff\xd9"

    def test_png_gif_jpeg_dimensions(self):
        self.assertEqual(G.image_size(self.png(1080, 1350)), (1080, 1350))
        self.assertEqual(G.image_size(b"GIF89a" + (540).to_bytes(2, "little") + (810).to_bytes(2, "little") + b"\x00"), (540, 810))
        self.assertEqual(G.image_size(self.jpeg(1000, 1500)), (1000, 1500))

    def test_image_info_from_bytes(self):
        data = self.png(1080, 1350)
        info = G.image_info_from_bytes(data)
        self.assertEqual((info["w"], info["h"], info["bytes"], info["err"]), (1080, 1350, len(data), None))
        self.assertIsNotNone(G.image_info_from_bytes(b"not an image")["err"])
        self.assertIsNone(G.image_size(b"\xff\xd8\xff\xd9"))


if __name__ == "__main__":
    unittest.main()
