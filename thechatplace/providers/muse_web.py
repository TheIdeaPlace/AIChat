"""DOM adapter for the experimental Muse web chat."""
import json
from urllib.parse import urlsplit

MUSE_URL = "https://muse.ai/"


def is_muse_url(url):
    try:
        parts = urlsplit(url)
        return parts.scheme == "https" and parts.netloc == "muse.ai"
    except ValueError:
        return False


def script(operation, draft="", target=""):
    args = json.dumps([operation, draft, target])
    return r"""(([operation, draft, target]) => {
      if (location.origin !== "https://muse.ai") return "";
      const visible = element => element.getClientRects().length > 0 &&
        getComputedStyle(element).visibility === "visible";
      const fields = [...document.querySelectorAll(
        "[data-hatch-composer-input-row] textarea[data-hatch-composer-prehydration-input]"
      )].filter(visible);
      const field = fields.length === 1 ? fields[0] : null;
      const composer = field?.closest("[data-hatch-composer-chrome]");
      const answer = value => JSON.stringify(value);
      if (operation === "read") {
        const messages = [...document.querySelectorAll("[data-message-accessibility-surrogate]")]
          .map(node => {
            const row = node.closest("[data-message-id]");
            return [row?.getAttribute("data-message-id"), node.textContent.trim()];
          }).filter(([id, text]) => id && /^(User|Assistant|System) message: /u.test(text));
        return answer({ready: Boolean(composer && !field.disabled && !field.readOnly), messages});
      }
      if (location.href !== target || !composer || field.disabled || field.readOnly)
        return answer("unavailable");
      if (operation === "stage") {
        if (field.value !== "") return answer("existing-draft");
        const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
        setter.call(field, draft);
        field.dispatchEvent(new Event("input", {bubbles: true}));
        return answer("staged");
      }
      if (operation !== "send" || field.value !== draft) return answer("draft-changed");
      const buttons = [...composer.querySelectorAll('button[aria-label="Send"]')].filter(
        button => visible(button) && !button.disabled && button.getAttribute("aria-disabled") !== "true");
      if (buttons.length !== 1) return answer("unavailable");
      buttons[0].click();
      return answer("clicked");
    })(""" + args + ")"
