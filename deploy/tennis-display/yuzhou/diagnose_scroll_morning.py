from __future__ import annotations
import argparse
from datetime import date, datetime, timedelta
import fcntl
import json
import os
import re
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from zoneinfo import ZoneInfo

HOME=Path.home()
CONFIG=HOME/'.config/tennis'
PRIVATE=CONFIG/'nearby-second'
STATE=HOME/'.local/state/tennis-direct'
PROJECT=HOME/'tennis'
TARGET_NAME='禹洲国际网球场'
TARGET_ID='yuzhou-international'
TARGET_ADDRESS='金港路333号'
SHANGHAI=ZoneInfo('Asia/Shanghai')


class CaptureDeadline(TimeoutError):
    pass


def check_deadline(deadline):
    if time.monotonic() >= deadline:
        raise CaptureDeadline("Nearby collection budget exhausted")


def monitor_env():
    pid=int(subprocess.check_output(['systemctl','--user','show','tennis-monitor.service','-p','MainPID','--value'],text=True,timeout=5))
    if pid<2:
        raise RuntimeError('Tennis monitor is not running')
    env=dict(p.split('=',1) for p in Path(f'/proc/{pid}/environ').read_bytes().decode(errors='replace').split('\0') if '=' in p)
    for k in ('PATH','DISPLAY','XAUTHORITY','LD_LIBRARY_PATH','MAGICK_CODER_MODULE_PATH','MAGICK_CONFIGURE_PATH','LANG','XDG_STATE_HOME'):
        if k in env: os.environ[k]=env[k]
    if not env.get('DISPLAY') or not env.get('XAUTHORITY'):
        raise RuntimeError('Dedicated display environment is missing')
    return env

def config_for_target(active):
    screen=json.loads(Path(active['screen_config']).read_text())
    screen.update(venue=TARGET_NAME,venue_id=TARGET_ID,venue_address=TARGET_ADDRESS,
                  collector_id='yuzhou-linux-1',distance_km=None,standard=None,environment='')
    screen['navigation'].update(entry_marker=TARGET_NAME,return_marker=TARGET_NAME)
    screen['venue_label_rect']=[45,30,190,40]
    screen['navigation']['entry_marker_rect']=[45,30,190,40]
    screen['navigation']['ocr_regions'][0]=[44,20,195,60]
    screen['navigation']['return_title_ocr_rect']=[21,331,211,32]
    screen.pop('court_labels',None)
    screen.pop('court_label_rect',None)
    PRIVATE.mkdir(mode=0o700,exist_ok=True)
    window=PRIVATE/'probe-window.json'
    window.write_text(json.dumps(screen,ensure_ascii=False,indent=2))
    active['venue_label']=TARGET_NAME
    active['screen_config']=str(window)
    active['home']['search_form']['card_title_rect']=[129,250,236,42]
    active['home']['search_form']['detail_title_rect']=[20,319,211,54]
    return active,screen

def require_idle():
    state=subprocess.check_output(['systemctl','--user','show','tennis-display-green-collect.service','-p','ActiveState','--value'],text=True,timeout=5).strip()
    if state in ('active','activating','deactivating'):
        raise RuntimeError(f'Green collector busy ({state})')

def words_line(words,rect=None):
    for word in sorted(words,key=lambda w:(round(w.y/8),w.x)):
        if rect and not (rect[0]<=word.x<=rect[0]+rect[2] and rect[1]<=word.y<=rect[1]+rect[3]):
            continue
        print(f'{word.x:6.1f} {word.y:6.1f} {word.text}',flush=True)

def probe(args, active, screen, deadline):
    from collect import merge_frame, publish, prove_court_columns, read_price_cells
    from tennis.wechat_session import WeChatSession, _cancel_capture
    from tennis.wechat_screen import (WeChatScreenCollector, WeChatScreenError, Word,
                                      _date_control, _date_tokens, _has_date_token, _verify_venue_address_text,
                                      _verify_visible_grid_date, _verify_visible_identity, _ocr, _point,
                                      capture_x11_window)
    def retry_texts(path, rect=None):
        rv=[]
        for scale, psm, options in [(4,7,()), (6,7,()), (6,6,()), (6,7,('-colorspace','Gray','-contrast-stretch','0x15%'))]:
            with tempfile.NamedTemporaryFile(suffix='.png') as output:
                cmd=['convert', str(path)]
                if rect is not None:
                    x,y,width,height=rect
                    cmd+=['-crop',f'{width}x{height}+{x}+{y}','+repage']
                cmd+=['-resize',f'{scale * 100}%',*options,f'PNG24:{output.name}']
                subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
                rv.append(''.join(w.text.replace(' ','') for w in _ocr(output.name,language='chi_sim',psm=psm,timeout=12)))
        return rv

    verified_title_aliases={TARGET_NAME,'可'+TARGET_NAME[1:],'融'+TARGET_NAME[1:],'画'+TARGET_NAME[1:]}

    verified_detail_aliases=verified_title_aliases|{'轧'+TARGET_NAME[1:]}

    class CalibrateSession(WeChatSession):
        def _public_home_guide(self,window):
            from tennis.wechat_screen import _normal_text
            rect=[0,240,409,508]
            words=self._capture_words(window,rect,scale=2)
            full=_normal_text(words)
            if '跳过' not in full:
                return False
            head=_normal_text(self._capture_words(window,[7,72,400,147],scale=2))
            if not any(label in head+full for label in ('订场地','场馆','目标地点')):
                return False
            for label in ('跳过引导','跳过'):
                try:
                    point=self._label_point(words,rect,label)
                except WeChatScreenError:
                    continue
                self._click(window,point)
                print('Dismissed the public mini-program tutorial',flush=True)
                self.sleep(2)
                return True
            return False

        def _home_search_point(self,window,home):
            try:
                point=super()._home_search_point(window,home)
            except WeChatScreenError:
                if self._public_home_guide(window):
                    return super()._home_search_point(window,home)
                for key,rect in (('guide-top',[0,15,409,225]),('guide-body',[0,240,409,508])):
                    path=capture_x11_window(window,backend=active.get('capture_backend','import'),rect=rect)
                    try:
                        shutil.copyfile(path,PRIVATE/('public-mini-'+key+'.png'))
                    finally:
                        path.unlink(missing_ok=True)
                    print('Public mini-program home '+key,flush=True)
                    words_line(self._capture_words(window,rect,scale=2))
                raise
            if self._public_home_guide(window):
                point=super()._home_search_point(window,home)
            print('Verified search navigation point:',point,flush=True)
            return point

        def _select_venue(self,window,home):
            try:
                return super()._select_venue(window,home)
            except WeChatScreenError as error:
                if str(error) != 'could not verify a public venue search form or history entry':
                    raise
                self._public_home_guide(window)
                try:
                    point=super()._home_search_point(window,home)
                except WeChatScreenError:
                    pass
                else:
                    print('Retrying the uniquely OCR-verified public search field',flush=True)
                    self._click(window,point)
                    self.sleep(2)
                    return super()._select_venue(window,home)
                after=capture_x11_window(window,backend=active.get('capture_backend','import'),rect=[0,242,409,510])
                try:
                    shutil.copyfile(after,PRIVATE/'public-mini-home-guide.png')
                finally:
                    after.unlink(missing_ok=True)
                print('Public home tutorial OCR:',flush=True)
                words_line(self._capture_words(window,[0,242,409,510],scale=2))
                raise

        def _detail_visible(self, window, form):
            if super()._detail_visible(window,form):
                return True
            rect=form['detail_title_rect']
            path=capture_x11_window(window,backend=active.get('capture_backend','import'),rect=rect)
            try:
                values=retry_texts(path)
                print('Detail title OCR retries:',values,flush=True)
                return any(text in verified_detail_aliases for text in values)
            finally:
                path.unlink(missing_ok=True)

        def _label_point(self, words, rect, text):
            try:
                return super()._label_point(words,rect,text)
            except WeChatScreenError:
                if text != TARGET_NAME or rect != active['home']['search_form']['card_title_rect']:
                    raise
                mini=self._find(active['mini'])
                title_path=capture_x11_window(mini['id'],backend=active.get('capture_backend','import'),rect=rect)
                try:
                    titles=retry_texts(title_path)
                    shutil.copyfile(title_path, PRIVATE/'public-result-title.png')
                finally:
                    title_path.unlink(missing_ok=True)
                print('Public result title retries:',titles,flush=True)
                # Parent method already independently proved the single-result footer.
                # Limit the calibrated variant to this exact crop. The resulting detail
                # must still independently prove the exact venue identity and address.
                if sum(value in verified_title_aliases for value in titles)>=2:
                    for alias in ('可'+TARGET_NAME[1:], '融'+TARGET_NAME[1:], '画'+TARGET_NAME[1:], TARGET_NAME[1:]):
                        try:
                            return super()._label_point(words,rect,alias)
                        except WeChatScreenError:
                            pass
                raise
    class YuzhouCollector(WeChatScreenCollector):
        def _checked_capture(self, window_id, *, navigation=False):
            check_deadline(deadline)
            # Green's optimized OCR regions miss 禹洲's wrapped address line.
            path, image, words = super()._checked_capture(window_id, navigation=False)
            if navigation:
                try:
                    words += self.date_strip_words(path)
                except BaseException:
                    path.unlink(missing_ok=True)
                    raise
            return path, image, words

        def date_strip_words(self, path):
            return self.crop_words(path, screen["navigation"]["date_strip_rect"], psm=6)

        def crop_words(self, path, rect, *, psm):
            check_deadline(deadline)
            left, top, width, height = rect
            scale = 3
            with tempfile.NamedTemporaryFile(suffix=".png") as crop:
                self._run(["convert", str(path), "-crop", f"{width}x{height}+{left}+{top}", "+repage",
                           "-resize", "300%", f"PNG24:{crop.name}"], timeout=10)
                text = _ocr(crop.name, language="chi_sim+eng", psm=psm, timeout=12)
            return [Word(word.text, round(word.left / scale) + left, round(word.top / scale) + top,
                         round(word.width / scale), round(word.height / scale), word.confidence) for word in text]

        def date_point(self, window, words, path, day, today):
            try:
                return _date_control(words, day=day, today=today, config=screen)
            except WeChatScreenError:
                strip = self.date_strip_words(path)
            try:
                return _date_control([*words, *strip], day=day, today=today, config=screen)
            except WeChatScreenError:
                pass
            offset = (date.fromisoformat(day) - today).days
            strip_rect = screen["navigation"]["date_strip_rect"]
            left, top, width, height = strip_rect
            visible = [word for word in [*strip, *words]
                       if left <= word.x < left + width and top <= word.y < top + height]
            labels = {word.text.replace(" ", "") for word in visible}
            if 2 <= offset <= 6 and {"今天", "明天"} <= labels:
                weekday = "一二三四五六日"[date.fromisoformat(day).weekday()]
                forms = {"周" + weekday, "星期" + weekday}
                matching = [word for word in visible if word.text.replace(" ", "") in forms]
                if matching and max(word.x for word in matching) - min(word.x for word in matching) < 12:
                    return round(matching[0].x), round(matching[0].y)
            try:
                return self._date_control_with_scroll(window, [*words, *strip], day=day, today=today)
            except WeChatScreenError:
                print(f"Venue date strip for {day}:", sorted(labels), flush=True)
                raise

        def _verify_navigation_marker(self, words, image_path, kind):
            try:
                super()._verify_navigation_marker(words, image_path, kind)
            except WeChatScreenError:
                if kind != "return" or not any(
                    text in verified_detail_aliases for text in
                    retry_texts(image_path, active["home"]["search_form"]["detail_title_rect"])
                ):
                    raise

        def _verify_venue_page_address(self, words, image_path):
            try:
                super()._verify_venue_page_address(words, image_path)
            except WeChatScreenError:
                tokens = (("金港", 140, 162, 418, 433), ("路", 158, 171, 418, 435),
                          ("333", 169, 193, 419, 438), ("号", 38, 60, 438, 453))
                hits = [[word for word in words if word.text == token and x0 <= word.x <= x1 and y0 <= word.y <= y1]
                        for token, x0, x1, y0, y1 in tokens]
                upper_digits = [word.text for word in words if 140 <= word.x <= 230 and 418 <= word.y <= 437
                                and re.fullmatch(r"\d+", word.text)]
                if all(len(found) == 1 for found in hits) and upper_digits == ["333"]:
                    return
                # Keep the title check independent. Read the street and complete
                # door number from the same venue frame, including a wrapped 号.
                addresses = retry_texts(image_path, [33, 405, 355, 58])
                for text in addresses:
                    try:
                        _verify_venue_address_text(text, self.config)
                    except WeChatScreenError:
                        continue
                    return
                number_pattern = r"金港路333(?!\d)"
                street = addresses
                if not any(re.search(number_pattern, text) for text in street):
                    street = self._address_ocr_texts(
                        image_path, [135, 414, 73, 26], language="chi_sim+eng",
                        preprocessing=("-resize", "600%"),
                    )
                door = self._address_ocr_texts(
                    image_path, [38, 434, 23, 24], language="chi_sim",
                    preprocessing=("-resize", "1200%", "-negate", "-threshold", "30%", "-negate"),
                )
                complete_number = any(re.search(number_pattern, text) for text in street)
                wrapped_suffix = len(hits[-1]) == 1 or (
                    len(door) == 2 and all(re.match(r"号(?!\d)", text) for text in door)
                )
                if complete_number and wrapped_suffix:
                    return
                print("Venue address crop OCR:", addresses, flush=True)
                print("Venue street and suffix OCR:", street, door, flush=True)
                words_line(words, (32, 402, 356, 61))
                raise

        def verify_venue(self, words, path):
            self._verify_navigation_marker(words, path, "return")
            self._verify_venue_page_address(words, path)

        def verify_grid(self, words, path, day):
            try:
                _verify_visible_identity(words, screen, day)
            except WeChatScreenError:
                try:
                    _verify_visible_grid_date(words, screen, day)
                except WeChatScreenError:
                    tokens = _date_tokens(day)
                    dates = self._address_ocr_texts(
                        path, screen["grid_date_rect"], language="chi_sim+eng", preprocessing=("-resize", "600%"),
                    )
                    if not any(_has_date_token(text, tokens) for text in dates):
                        print(f"Grid date OCR for {day}:", dates, flush=True)
                        raise
                rect = screen["venue_label_rect"]
                if not self._crop_label_matches(path, rect, TARGET_NAME) and not any(
                    text in verified_detail_aliases for text in retry_texts(path, rect)
                ):
                    raise

        def venue_view(self, window, previous_day):
            path, _, words = self._checked_capture(window)
            try:
                if previous_day is None:
                    self.verify_venue(words, path)
                    return path, words
                try:
                    self.verify_grid(words, path, previous_day)
                except WeChatScreenError:
                    self.verify_venue(words, path)
                    return path, words
                point = _point(screen["navigation"]["return_to_venue"], "navigation.return_to_venue")
                check_deadline(deadline)
                self._click_navigation(window, point, page="grid")
            except BaseException:
                path.unlink(missing_ok=True)
                raise
            path.unlink(missing_ok=True)

            self._sleep(float(screen.get("navigation_settle_seconds", 1)))
            for attempt in range(3):
                path, _, words = self._checked_capture(window)
                try:
                    self.verify_venue(words, path)
                except BaseException as error:
                    path.unlink(missing_ok=True)
                    if attempt == 2 or not isinstance(error, WeChatScreenError):
                        raise
                    self._sleep(float(screen.get("navigation_retry_seconds", 1)))
                else:
                    return path, words

        def grid_view(self, window, day):
            for attempt in range(3):
                path, image, words = self._checked_capture(window)
                cap = datetime.now(SHANGHAI)
                try:
                    self.verify_grid(words, path, day)
                except BaseException as error:
                    path.unlink(missing_ok=True)
                    if attempt == 2 or not isinstance(error, WeChatScreenError):
                        raise
                    self._sleep(float(screen.get("navigation_retry_seconds", 1)))
                else:
                    return path, image, words, cap

        def capture_day(self, window, day, frame):
            evidence = {}
            previous = None
            first_cap = None
            columns = None
            try:
                for index in range(9):
                    if index:
                        check_deadline(deadline)
                        self._wheel_grid(window, (110, 580))
                        self._sleep(1.4)
                        path, image, words = self._checked_capture(window)
                        frame = path, image, words, datetime.now(SHANGHAI)
                    path, image, words, cap = frame
                    try:
                        if index:
                            self.verify_grid(words, path, day)
                        else:
                            try:
                                columns = prove_court_columns(words, args.header, args.court, image)
                            except RuntimeError:
                                header = [60, 255, 100, 45]
                                columns = prove_court_columns(self.crop_words(path, header, psm=7),
                                                              header, args.court, image)
                        anchors = {}
                        rows = read_price_cells(path, image, words, args, args.court, columns=columns,
                                               require_target=False, anchors=anchors)
                        previous = merge_frame(evidence, previous, rows, anchors)
                        if previous is None:
                            break
                        if evidence and first_cap is None:
                            first_cap = cap
                    finally:
                        path.unlink(missing_ok=True)
            except (WeChatScreenError, RuntimeError, CaptureDeadline) as error:
                print(f"Nearby {day}: stopped further reads: {error}", flush=True)
            return first_cap, list(evidence.values())

    signal.signal(signal.SIGTERM, _cancel_capture)
    session = CalibrateSession(active)
    successes = 0
    try:
        check_deadline(deadline)
        session.bootstrap()
        collector = YuzhouCollector(active["screen_config"])
        window = collector._window_id()
        previous_day = None
        uncertain_grid = False
        recovered = False
        args.court = ["室外1号场"]
        args.header = [65, 265, 88, 26]
        args.grid = [10, 289, 145, 388]
        args.clocks_end = 46
        for day in args.date:
            today = datetime.now(SHANGHAI).date()
            if day < today.isoformat():
                continue
            try:
                venue, words = collector.venue_view(window, previous_day)
            except CaptureDeadline:
                break
            except WeChatScreenError as error:
                if recovered or not (uncertain_grid or previous_day is not None):
                    print(f"Nearby {day}: no verified venue view: {error}", flush=True)
                    continue
                # Never click Back on an unverified grid. A managed restart is
                # limited to query-owned mini-program windows and one attempt.
                recovered = True
                session.cleanup()
                try:
                    check_deadline(deadline)
                    session.sleep(1)
                    session.bootstrap()
                    window = collector._window_id()
                    venue, words = collector.venue_view(window, None)
                except (WeChatScreenError, CaptureDeadline) as recovery_error:
                    from tennis.wechat_session import LoginRequired
                    if isinstance(recovery_error, LoginRequired):
                        raise
                    print(f"Nearby {day}: could not re-establish venue identity: {recovery_error}", flush=True)
                    break
            previous_day = None
            uncertain_grid = False
            try:
                if args.venue_only:
                    words_line(words, (8, 300, 388, 380))
                    return 0
                point = collector.date_point(window, words, venue, day, today)
            except WeChatScreenError as error:
                print(f"Nearby {day}: date could not be verified: {error}", flush=True)
                continue
            except CaptureDeadline:
                break
            finally:
                venue.unlink(missing_ok=True)
            try:
                check_deadline(deadline)
                collector._click_navigation(window, point, page="venue")
                collector._sleep(float(screen.get("grid_settle_seconds", 2)))
                frame = collector.grid_view(window, day)
            except WeChatScreenError as error:
                uncertain_grid = True
                print(f"Nearby {day}: no exact dated grid: {error}", flush=True)
                continue
            except CaptureDeadline:
                break
            previous_day = day
            captured_at, rows = collector.capture_day(window, day, frame)
            if rows and captured_at is not None and publish(day, rows, captured_at):
                successes += 1
                print(json.dumps({"venue": TARGET_NAME, "date": day, "captured_at": captured_at.isoformat(),
                                  "verified_hours": len(rows)}, ensure_ascii=False), flush=True)
            if time.monotonic() >= deadline:
                break
    finally:
        session.cleanup()
    return 0 if successes else 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", action="append", required=True, help="ISO date, in ascending order")
    parser.add_argument("--budget", type=int, default=550, help="capture budget in seconds")
    parser.add_argument("--venue-only", action="store_true")
    args = parser.parse_args()
    today = datetime.now(SHANGHAI).date()
    horizon_end = today + timedelta(days=13 - today.weekday())
    try:
        dates = [date.fromisoformat(value) for value in args.date]
    except ValueError:
        parser.error("use YYYY-MM-DD for every requested date")
    if (any(parsed.isoformat() != original or not today <= parsed <= horizon_end
            for parsed, original in zip(dates, args.date))
            or dates != sorted(set(dates)) or args.budget <= 0):
        parser.error("provide distinct ascending dates from Shanghai today through the second Sunday and a positive budget")
    deadline = time.monotonic() + args.budget
    require_idle()
    env = monitor_env()
    state = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state") / "tennis"
    active = json.loads((CONFIG / "green-session.json").read_text())
    lock = Path(active.get("display_lock", state / "wechat-display.lock"))
    with lock.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require_idle()
        active, screen = config_for_target(active)
        with tempfile.TemporaryDirectory(dir="/dev/shm", prefix="tennis-nearby-second-") as tmp:
            model_dir = Path(tmp) / "models"
            model_dir.mkdir()
            models = Path(env["TESSDATA_PREFIX"])
            for filename in ("chi_sim.traineddata", "eng.traineddata"):
                shutil.copyfile(models / filename, model_dir / filename)
            for dirname in ("configs", "tessconfigs"):
                if (models / dirname).is_dir():
                    shutil.copytree(models / dirname, model_dir / dirname)
            if not (model_dir / "configs" / "tsv").is_file():
                raise RuntimeError("Tesseract TSV configuration missing")
            os.environ.update(TESSDATA_PREFIX=str(model_dir), TMPDIR=tmp, OMP_THREAD_LIMIT="1", OMP_NUM_THREADS="1")
            tempfile.tempdir = tmp
            return probe(args, active, screen, deadline)


if __name__ == "__main__":
    os.umask(0o077)
    sys.path.insert(0, str(PROJECT))
    from tennis.wechat_session import LoginRequired
    try:
        sys.exit(main())
    except LoginRequired:
        print("TENNIS_SOURCE_STATUS=WECHAT_LOGIN_REQUIRED", file=sys.stderr)
        sys.exit(3)
    except Exception as error:
        print(f"Nearby capture unavailable: {error}", file=sys.stderr)
        sys.exit(2)
