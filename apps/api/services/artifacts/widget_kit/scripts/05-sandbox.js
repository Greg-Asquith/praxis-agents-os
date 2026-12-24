// apps/api/services/artifacts/widget_kit/scripts/05-sandbox.js

// Closes the ways out that the served policy leaves open, before any widget script runs.
// The Connection-Allowlist header covers these too, but only Chromium reads it.

// A connection to another computer. connect-src doesn't cover it.
delete window.RTCPeerConnection
delete window.webkitRTCPeerConnection

// These build elements without the checked calls below or a Trusted Types check.
delete window.XSLTProcessor
delete window.customElements
delete window.CustomElementRegistry
delete Document.parseHTML
delete Element.prototype.setHTML
delete ShadowRoot.prototype.setHTML

// A link can open a connection with preconnect, and a frame starts with every global back.
// The classes leave the window, so a widget script can't change what the check compares with.
const { HTMLFrameElement: Frame, HTMLIFrameElement: InlineFrame, HTMLLinkElement: Link } = window
delete window.HTMLFrameElement
delete window.HTMLIFrameElement
delete window.HTMLLinkElement

const { apply } = Reflect

function checkElements(prototype, method, find = (made) => made) {
  const original = prototype[method]
  Object.defineProperty(prototype, method, {
    configurable: false,
    writable: false,
    value: function (...args) {
      const made = apply(original, this, args)
      const node = find(made)
      if (node instanceof Link || node instanceof InlineFrame || node instanceof Frame) {
        throw new TypeError("A widget can't create a link or frame element")
      }
      return made
    },
  })
}

checkElements(Document.prototype, "createElement")
checkElements(Document.prototype, "createElementNS")
checkElements(DOMImplementation.prototype, "createDocument", (page) => page.documentElement)
