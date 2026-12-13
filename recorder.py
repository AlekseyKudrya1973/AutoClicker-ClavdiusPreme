"""Clavdius preme — запись макроса с клавиатуры.

Порядок (решение владельца 11.12.2026): в редакторе макросов нажимают кнопку
«● Запись» (arm) — программа ЖДЁТ F11. Человек переключается в свою программу
и жмёт F11 — запись пошла; F12 — запись кончилась. Без кнопки F11 и F12
программа не трогает: они уходят программам как обычно.

Здесь только логика (без Windows и окон), чтобы её можно было проверить тестами:
  RecorderState.on_key — вызывается перехватчиком на каждое нажатие/отпускание;
  RecorderState.arm / disarm / cancel / stop_now — кнопка и закрытие редактора;
  build_events         — превращает записанное в события макроса
                         «зажал» / «отпустил» с паузами между ними.
"""

import threading

VK_F11 = 0x7A
VK_F12 = 0x7B

MAX_DELAY_MS = 600000        # 10 минут — предел паузы у события
PAUSE_ROW_MS = 20            # пауза с этой длины — отдельной строкой «Пауза»


class RecorderState:
    """Состояние записи. on_key вызывается из потока перехватчика и должен
    отвечать мгновенно: только запомнить событие и подать сигнал.

    Сигналы notify(...):
      ("start", arm_id)            — запись началась;
      ("stop", raw, stop_t, arm_id) — запись кончилась; raw — ЭТА запись целиком
                                    (отцеплена сразу, следующая F11 её не тронет),
                                    stop_t — момент нажатия F12.
    arm_id — номер нажатия кнопки «Запись»: по нему окно отличает запись своего
    редактора от записи уже закрытого (сигнал мог лежать в очереди).
    """

    def __init__(self, can_start=None, notify=None):
        self.can_start = can_start or (lambda: True)
        self.notify = notify or (lambda message: None)
        self.recording = False
        self.armed = False           # нажата кнопка «Запись», ждём F11
        self.arm_id = 0              # номер последнего нажатия кнопки
        self.stopped_at = None       # время нажатия F12 (perf_counter)
        self._raw = []
        # Общий замок: и для записи, и для перехода «старт проигрывания»
        # (см. AutoKeyApp.start) — чтобы F11 и «Старт» не прошли оба сразу.
        self.lock = threading.RLock()
        self._latched = set()        # F11/F12, чьё нажатие забрали: забираем и
                                     # автоповтор, и отпускание этой же клавиши
        self._forwarded = set()      # F12, чьё нажатие ушло программам: до
                                     # отпускания так и отдаём (даже если F11
                                     # успела начать запись)
        self.stop_count = 0          # сколько раз останавливали запись

    def on_key(self, vk, is_down, scan, ext, t):
        """Одно событие клавиатуры. True — забрать клавишу себе (не отдавать
        программам), False — пропустить дальше как обычно.

        F11 программа забирает, только пока ждёт её (нажата кнопка «Запись»)
        или пока идёт запись. F12 забирает только во время записи. В остальное
        время обе клавиши уходят программам как обычно.
        Решение принимается по нажатию и держится до отпускания: автоповтор
        удерживаемой F12 не уходит в программу, удерживаемая F11 не начинает
        вторую запись, а F11, ушедшая программе, остаётся её до отпускания
        (даже если кнопку «Запись» нажали, пока F11 была зажата).
        """
        if vk in (VK_F11, VK_F12):
            if vk in self._latched:
                if not is_down:
                    self._latched.discard(vk)
                return True                       # автоповтор / отпускание
            if vk in self._forwarded:
                if not is_down:
                    self._forwarded.discard(vk)
                return False                      # нажатие программы — до конца её
            if not is_down:
                return False                      # чужое отпускание — дальше
            with self.lock:
                if vk == VK_F11:
                    if self.recording or self.armed:  # наша F11
                        self._latched.add(vk)
                        self._start()
                        return True
                    self._forwarded.add(vk)
                    return False                      # обычная F11 — программам
                if self.recording:                    # F12 во время записи
                    self._latched.add(vk)
                    self._stop(t)
                    return True
                self._forwarded.add(vk)
                return False                          # обычная F12 — программам

        if self.recording:
            with self.lock:
                if self.recording:
                    self._raw.append((vk, bool(is_down), scan, bool(ext), t))
        return False

    def arm(self):
        """Кнопка «Запись»: ждать F11. Возвращает номер ожидания или None,
        если запись уже идёт (тогда ждать нечего)."""
        with self.lock:
            if self.recording:
                return None
            self.arm_id += 1
            self.armed = True
            return self.arm_id

    def disarm(self):
        """Снять ожидание F11 (повторный щелчок по кнопке). Идущую запись
        не трогает. True — ожидание было и снято."""
        with self.lock:
            was = self.armed
            self.armed = False
            return was

    def cancel(self):
        """Закрыли редактор: ожидание снять, идущую запись выбросить —
        без сигнала «stop». True — было что сбрасывать."""
        with self.lock:
            was = self.armed or self.recording
            if self.recording:
                self.stop_count += 1
            self.armed = False
            self.recording = False
            self._raw = []
            return was

    def stop_now(self, t):
        """Конец записи кнопкой (как F12): записанное уходит сигналом «stop»."""
        self._stop(t)

    def _start(self):
        with self.lock:
            if self.recording or not self.armed:
                return
            try:
                allowed = self.can_start()
            except Exception:
                allowed = False
            if not allowed:
                return                            # ожидание остаётся
            self._raw = []
            self.armed = False
            self.recording = True
            arm_id = self.arm_id
        self.notify(("start", arm_id))

    def _stop(self, t):
        with self.lock:
            if not self.recording:
                return
            self.recording = False
            self.stopped_at = t
            self.stop_count += 1
            raw, self._raw = self._raw, []
            arm_id = self.arm_id
        self.notify(("stop", raw, t, arm_id))

    def take(self):
        """Забрать записанное (и очистить)."""
        with self.lock:
            raw, self._raw = self._raw, []
        return raw


def _delay_ms(t, prev_t):
    if prev_t is None or t is None:
        return 0
    return min(max(int(round((t - prev_t) * 1000)), 0), MAX_DELAY_MS)


def build_events(raw, key_name=None, stop_t=None):
    """Записанное → события макроса.

    raw — [(vk, is_down, scan, ext, t_sec), ...] в порядке поступления.
    Правила:
      * автоповтор (Windows шлёт «нажато» снова и снова, пока клавиша
        зажата) — выбрасывается, остаётся одно «зажал»;
      * «отпустил» без «зажал» (клавишу держали ещё до F11) — выбрасывается;
      * пауза перед первым событием — 0; дальше — разница времени в мс,
        не больше 10 минут;
      * клавиши, не отпущенные к F12, получают «отпустил» в конце —
        чтобы при проигрывании ничего не залипло; его пауза — до момента
        F12 (stop_t), если он известен;
      * соседние «зажал X» + «отпустил X» склеиваются в одно нажатие
        с удержанием (merge_taps).
    """
    key_name = key_name or (lambda vk: "0x%X" % vk)
    events = []
    held = {}                 # (vk, ext) -> scan
    prev_t = None

    def name_of(vk, ext):
        if vk == 0x0D and ext:
            return "Num Enter"
        return key_name(vk)

    def add(vk, is_down, scan, ext, delay_ms):
        events.append({
            "vk": vk,
            "name": "%s %s" % (name_of(vk, ext), "↓" if is_down else "↑"),
            "delay": delay_ms,
            "jitter": 0,
            "action": "down" if is_down else "up",
            "scan": scan,
            "ext": ext,
        })

    for vk, is_down, scan, ext, t in raw:
        key = (vk, ext)
        if is_down:
            if key in held:
                continue                      # автоповтор
            held[key] = scan
        else:
            if key not in held:
                continue                      # зажали до начала записи
            scan = held.pop(key)
        delay_ms = _delay_ms(t, prev_t)
        prev_t = t
        add(vk, is_down, scan, ext, delay_ms)

    first = True
    for (vk, ext), scan in held.items():
        # первая — через сколько после последнего события нажали F12
        add(vk, False, scan, ext, _delay_ms(stop_t, prev_t) if first else 0)
        first = False
    return merge_taps(events)


def split_pauses(events, minimum=PAUSE_ROW_MS):
    """Паузы длиннее minimum — отдельными строками «Пауза» (решение Алекса 12.12).

    Раньше пауза лежала в «Задержке» следующего нажатия: в таблице её не
    видно, и править её можно было только там же. Теперь она — своя строка,
    а у нажатия задержка 0. Для проигрывания разницы нет: ждём паузу, потом
    нажимаем.
    """
    result = []
    for event in events:
        delay = _as_ms(event.get("delay", 0))
        if delay >= minimum:
            result.append({
                "vk": None,
                "name": "Пауза",
                "delay": delay,
                "jitter": 0,
                "action": "pause",
            })
            event = dict(event)
            event["delay"] = 0
        result.append(event)
    return result


def _as_ms(value):
    """Целое ≥ 0 из настройки: «600», 600.0, строка — всё в мс."""
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return 0
    return max(0, min(number, MAX_DELAY_MS))


def merge_taps(events):
    """«Зажал X» и сразу за ним «отпустил X» → одно нажатие X с удержанием.

    Склеиваются только соседние события одной клавиши: если между ними
    нажималось что-то ещё (держу W, жму Пробел), остаются отдельные ↓ / ↑ —
    проигрывание от этого не меняется, а строк в редакторе вдвое меньше.
    Пауза следующего события по-прежнему отсчитывается от отпускания.
    """
    merged = []
    i = 0
    while i < len(events):
        event = events[i]
        nxt = events[i + 1] if i + 1 < len(events) else None
        if (event.get("action") == "down" and nxt is not None
                and nxt.get("action") == "up"
                and nxt.get("vk") == event.get("vk")
                and nxt.get("ext") == event.get("ext")):
            name = event.get("name", "")
            if name.endswith(" ↓"):
                name = name[:-2]
            merged.append({
                "vk": event["vk"],
                "name": name,
                "delay": event.get("delay", 0),
                "jitter": 0,
                "hold": nxt.get("delay", 0),
                "scan": event.get("scan"),
                "ext": event.get("ext"),
            })
            i += 2
            continue
        merged.append(event)
        i += 1
    return merged
