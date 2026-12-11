// apps/web/src/frames/inert-links.ts

// The email frames can't open links, and a click that navigated one would put
// another page on the card's message channel.
export function keepLinksInert(root: HTMLElement) {
  root.addEventListener("click", (event) => {
    if (event.target instanceof Element && event.target.closest("a")) {
      event.preventDefault()
    }
  })
}
