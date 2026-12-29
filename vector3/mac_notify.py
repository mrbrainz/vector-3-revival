"""Sends one Mac notification as Vector 3. A program of its own, run inside Vector 3.app:

    "Vector 3.app/Contents/MacOS/Vector 3" vector3/mac_notify.py ask
    "Vector 3.app/Contents/MacOS/Vector 3" vector3/mac_notify.py send TITLE MESSAGE

Never import this into the app. A mistake in what the Mac calls back ends the whole program at
once, and the app may be looking after a hot printer. Here it only costs a notification.

"ask" lets the Mac put its question, "allow notifications?", and only ever does so once: after
that the answer is in System Settings. "send" never asks. Its exit code is 0 if it was sent, or
if the person has said no, which is respected. Anything else means: tell them another way.
"""
import os
import sys
import threading

SENT, FAILED, NOT_ASKED = 0, 1, 3
NOT_DETERMINED, DENIED = 0, 1                   # the Mac's own numbers
ALERT = 4
FRAMEWORK = "/System/Library/Frameworks/UserNotifications.framework"
BLOCKS = {                                      # what the Mac gives to each call back
    b"getNotificationSettingsWithCompletionHandler:": (2, b"@"),
    b"requestAuthorizationWithOptions:completionHandler:": (3, b"Z", b"@"),
    b"addNotificationRequest:withCompletionHandler:": (3, b"@"),
}


def load():
    """The Mac's notification classes, by name."""
    import objc
    names = {}
    objc.loadBundle("UserNotifications", names, FRAMEWORK, scan_classes=False)
    for call, (place, *given) in BLOCKS.items():
        arguments = {0: {"type": b"^v"}, **{i: {"type": each} for i, each in enumerate(given, 1)}}
        objc.registerMetaDataForSelector(b"UNUserNotificationCenter", call, {"arguments": {
            place: {"callable": {"retval": {"type": b"v"}, "arguments": arguments}}}})
    return {name: objc.lookUpClass(name) for name in (
        "UNUserNotificationCenter", "UNMutableNotificationContent", "UNNotificationRequest")}


def wait_for(call, seconds):
    """What the Mac answers, as a tuple, or None if it does not in time."""
    answers, answered = [], threading.Event()

    def back(*given):
        answers.append(given)
        answered.set()                          # and returns nothing, as it must
    call(back)
    return answers[0] if answered.wait(seconds) else None


def ask(mac, seconds=600):
    centre = mac["UNUserNotificationCenter"].currentNotificationCenter()
    answer = wait_for(lambda back: centre.requestAuthorizationWithOptions_completionHandler_(
        ALERT, back), seconds)
    return SENT if answer and answer[0] else FAILED


def send(mac, title, message, seconds=5):
    centre = mac["UNUserNotificationCenter"].currentNotificationCenter()
    settings = wait_for(centre.getNotificationSettingsWithCompletionHandler_, seconds)
    if settings is None:
        return FAILED
    allowed = settings[0].authorizationStatus()
    if allowed == DENIED:
        return SENT
    if allowed == NOT_DETERMINED:
        return NOT_ASKED
    content = mac["UNMutableNotificationContent"].alloc().init()
    content.setTitle_(title)
    content.setBody_(message)
    request = mac["UNNotificationRequest"].requestWithIdentifier_content_trigger_(
        os.urandom(8).hex(), content, None)
    problem = wait_for(lambda back: centre.addNotificationRequest_withCompletionHandler_(
        request, back), seconds)
    return SENT if problem and problem[0] is None else FAILED


def main(words):
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return FAILED                           # nobody is looking: a test, for instance
    if words == ["ask"]:
        return ask(load())
    if len(words) == 3 and words[0] == "send":
        return send(load(), *words[1:])
    return FAILED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
