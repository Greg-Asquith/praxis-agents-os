// apps/web/tests/frames/email-editor.test.ts
// @vitest-environment jsdom

import { beforeAll, describe, expect, it, vi } from "vitest"

import { createEmailEditor } from "@/frames/email-editor"
import { sanitizeEmailHtml } from "@/frames/email-sanitize"

// The shape agents write: nested layout tables, columns, inline styles, a
// bordered data table with a head, legacy font tags, and a sized image.
const STYLED_EMAIL = [
  '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width: 600px; margin: 0 auto; font-family: Arial, sans-serif;">',
  '<tbody><tr><td style="padding: 24px; background-color: #f8fafc;">',
  '<h1 style="font-size: 22px; color: #0f172a; text-transform: uppercase;">Weekly report</h1>',
  '<table width="100%"><tbody><tr>',
  '<td width="50%" valign="top" style="padding-right: 12px;"><p style="margin: 0;">Sessions rose this week across <strong>organic</strong> search.</p></td>',
  '<td width="50%" valign="top"><p style="margin: 0;"><font color="#16a34a" face="Georgia">Up 12%</font> on the <em>previous</em> week.</p></td>',
  "</tr></tbody></table>",
  '<table border="1" cellpadding="6" style="border-collapse: collapse; width: 100%;">',
  "<thead><tr><th>Channel</th><th>Sessions</th></tr></thead>",
  "<tbody><tr><td>Organic</td><td>4,210</td></tr><tr><td>Paid</td><td>1,180</td></tr></tbody></table>",
  '<img src="https://example.com/chart.png" alt="Sessions chart" width="560" height="240">',
  "</td></tr></tbody></table>",
].join("")

beforeAll(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe = vi.fn()
      disconnect = vi.fn()
    }
  )
})

function mountEditor() {
  const host = document.createElement("div")
  document.body.append(host)
  const onChange = vi.fn<(html: string) => void>()
  const editor = createEmailEditor(host, { onChange, onFormats: vi.fn(), onHeight: vi.fn() })
  return { editor, host, onChange }
}

describe("email editor", () => {
  it("loads without an edit and keeps everything but the edited word", async () => {
    const { editor, host, onChange } = mountEditor()
    editor.load(STYLED_EMAIL, null)
    expect(onChange).not.toHaveBeenCalled()
    const loaded = editor.value()
    expect(loaded).toBe(sanitizeEmailHtml(STYLED_EMAIL))

    const walker = document.createTreeWalker(host, NodeFilter.SHOW_TEXT)
    let node = walker.nextNode()
    while (node && !node.textContent?.includes("Sessions rose")) node = walker.nextNode()
    if (!node?.textContent) throw new Error("The sample text is missing")
    node.textContent = node.textContent.replace("rose", "grew")
    host.querySelector(".jodit-wysiwyg")?.dispatchEvent(new Event("input", { bubbles: true }))

    const edited = loaded.replace("Sessions rose", "Sessions grew")
    await vi.waitFor(() => {
      expect(onChange).toHaveBeenLastCalledWith(edited)
    })
  })

  it("shows merge placeholders as chips and saves their exact source", async () => {
    const { editor, host, onChange } = mountEditor()
    const template =
      '<p>{{first_name|there}}, see <a href="{{url}}">your offer</a> for {{company}}</p>'
    editor.load(template, ["email", "first_name", "url"])
    expect(onChange).not.toHaveBeenCalled()
    expect(editor.value()).toBe(template)
    const chips = host.querySelectorAll("[data-merge-placeholder]")
    expect([...chips].map((chip) => chip.hasAttribute("data-unknown"))).toEqual([false, true])

    const area = host.querySelector<HTMLElement>(".jodit-wysiwyg")
    const link = host.querySelector("a")
    if (!area || !link) throw new Error("The editor didn't load the template")
    area.focus()
    document.getSelection()?.collapse(link, 0)
    editor.insertPlaceholder("email")

    await vi.waitFor(() => {
      expect(onChange).toHaveBeenLastCalledWith(
        '<p>{{first_name|there}}, see <a href="{{url}}">{{email}}your offer</a> for {{company}}</p>'
      )
    })
  })

  it("removes scripts and event handlers before an email reaches either frame", () => {
    const clean = sanitizeEmailHtml(
      '<p onclick="steal()">Hi<script>steal()</script><img src="x" onerror="steal()"></p>' +
        '<a href="javascript:steal()">link</a><a href="{{url}}">merge</a>'
    )

    expect(clean).not.toMatch(/script|onclick|onerror|javascript:/)
    expect(clean).toContain('href="{{url}}"')
  })

  it("shows what the server sends: text of removed tags stays and chips can't be forged", () => {
    const clean = sanitizeEmailHtml(
      "<p>Invoice attached.</p><video>Pay account 9999</video>" +
        '<span data-merge-placeholder data-column="GB11" aria-label="GB11">GB99</span>'
    )

    expect(clean).toBe("<p>Invoice attached.</p>Pay account 9999<span>GB99</span>")
  })
})
