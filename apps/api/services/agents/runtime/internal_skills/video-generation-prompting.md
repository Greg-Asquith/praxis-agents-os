---
name: video-generation-prompting
human_name: Video Generation Prompting
description: Use when writing or troubleshooting prompts for generate_video or edit_video: text to video, reference images and character sheets, keyframes, video editing, character swaps, motion reference, 3D previs, stories made from several clips, on-screen text, and sound.
---

# Video generation prompting

How to write prompts for `generate_video` and `edit_video`. Load
`internal-video-creation-and-editing` too for the workflow: cutting, captions,
checking clips with `ask_video`, and reporting.

Every clip costs money and needs the person's approval. Ask before you spend on
another take.

## General rules

### Refer to each input

- On Muse Video 2, name each input by its tag (`@Image1`, `@Video1`) and say
  what it is for: "the man from `@Image1`", "the camera move of `@Video1`".
  Tags are case-sensitive and count from 1, in the order you pass each type.
- On other models, name inputs by order ("the first image", "the second clip")
  and state each one's role.
- Never name an input you didn't pass.

### Describe only what to see and hear

- The prompt describes this clip. A production note such as "add a title card
  later" can be drawn into the video.
- Say what you want ("in a blue suit"), not what you don't ("not in her
  scrubs"). Naming an unwanted item can make it appear.
- Characters can speak when the prompt has no dialogue. For none, write "no
  speech". For no music, write "no music". Models sometimes ignore both, and no
  tool here removes a clip's sound, so tell the person when it happens.

### On-screen text

Prefer text added with `cut_video_clips`, which stays sharp and editable. When
the text must be part of the scene, such as a shop sign:

- Quote every word exactly, including prices and labels, even when a reference
  image shows them. Open wording ("a menu") produces invented text.
- Name the surface, the reading order, and any surface that must stay blank, and
  keep the text large.
- Example: `Use @Image1 for the sign's layout and lettering. The sign reads
  exactly "TODAY'S SPECIAL: TOMATO SOUP $8". The lettering stays unchanged as
  the camera tilts down and back up.`
- Check the spelling with `ask_video`.

### Length

- About 10 seconds gives the best quality and follows the prompt most closely.
- A longer take suits one continuous action with few beats. With many beats, a
  long take can drop or reorder them, so split the scene into clips.

### Input clips

Each model lists the clips it takes. Muse Video 2 is strict: 24 frames a second,
a 720p size such as 1280x720 or 720x1280, and 4 to 30 seconds together.
`cut_video_clips` shortens a clip, but doesn't convert its frame rate or size to
fit, so use another model for phone footage.

## Text to video

- Keep each clip to one clear action or a short sequence of beats.
- Keep the person's wording. Heavy rewriting often lowers quality.
- For one unbroken shot, write "one continuous shot, no cuts". Clips of about 20
  seconds or more can otherwise gain a jump cut.
- Put spoken lines in quotation marks with the speaker named, once each.
- Models add light to dark scenes. To keep a dark look, make a still with
  `generate_image` and pass it as a reference.
- Objects can vanish from hands, and damage can reset after a cut. Name every
  held prop, restate changes in each shot, and break a fight or chase into short
  shots.
- Match the camera to the action. A static camera on a sprint rarely works, and
  fast camera moves lose fine detail.

## Reference images

### Character and product sheets

Several views beat a single photo, which loses graphics and back details first.

| Subject | Useful views |
| --- | --- |
| Person or character | Front, side, and back, plus a face close-up when likeness matters |
| Product or detailed prop | Front, side, back, and top, plus close-ups of graphics and materials |
| Animal or stylised subject | Consistent views of its shape, markings, and art style |

Every view and the text must agree. Images outweigh text that contradicts them,
so fix a conflicting image with `edit_image` first.

### Name subjects

- On first mention write "Maya from `@Image1`", then use the name.
- Give a mascot or creature a size ("a 3.5-foot living character"), and avoid
  "plush", "toy", or "small" unless you mean it.
- Where fine detail matters, use about 10 or fewer distinct subjects, and name
  the accessories and logos to keep.
- In a group of three or more, check every person. Above about 12, faces and
  accessories drift.

### Style, keyframes, and places

- A sheet carries its art style. Keeping each subject's own style is more
  reliable than restyling them all.
- Give each keyframe a role: the opening, the closing, or where a shot starts
  ("Shot 2 opens on `@Image4`"). Describe the motion between them. Times in a
  prompt are guidance, not exact.
- Make a place image the setting ("the whole scene takes place in `@Image4`"),
  or it can appear as a poster or a screen.
- Call a rough blocking image "a layout" and ask for photorealism. Avoid
  "render", "mannequin", and "placeholder". A photoreal version made with
  `edit_image` works better than the layout.

## Edit a clip

- State the edit plainly: "make the jacket red", "replace the dog with a cat".
  Name what must stay the same once. Stacked demands ("preserve 100%, ONLY
  change X") can return the clip unchanged.
- If a clip is continued rather than restyled, write "restyle `@Video1`, do not
  continue it".
- To keep the sound in a visual edit on Muse Video 2, end with "Keep `@Video1`'s
  original audio unchanged."
- For a product or character swap on a model that takes guide images:
  1. Take a clean frame with `generate_image_from_video`.
  2. Make the swap in that frame with `edit_image`, matching the clip's light,
     colour, and sharpness.
  3. Pass it to `edit_video` as `image_file_ids`.
- Ask for burned-in subtitles to be removed. Don't blur them first.

## Motion reference

- Name each role ("the dance from `@Video1`, the person from `@Image1`") and
  keep the prompt short.
- Use clear footage that shows the whole body.

## 3D previs

A rough 3D blockout can set the camera, positions, and timing:

- Use coloured shapes for positions and timing, or posed figures when exact body
  movement matters.
- Keep each piece to 10 seconds or less, ending on a cut, and hold each shot for
  3 seconds or more. Very quick cuts get skipped.
- Say what it supplies ("the camera, positions, and timing of `@Video1`") and map
  every shape ("the red capsule is Maya from `@Image1`"). Spend the rest of the
  prompt on look, expression, and sound.

## Stories made from several clips

No model continues a clip, so make each part on its own and join them with
`cut_video_clips`:

- Make a character sheet first and pass it with every clip.
- Keep the shape, resolution, and style the same in every prompt, and write "no
  music", then add one track when you join them.
- To start near where the last clip ended, make a still of its last
  moment with `generate_image_from_video` and pass it as the opening image.
- When the end of a good clip goes wrong, cut it at a pause and generate only the
  rest, with the same wording for that part.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Unwanted speech | Add "no speech". |
| Garbled text | Quote the exact words, or add the text with `cut_video_clips`. |
| Subject doesn't match its reference | Fix conflicting images first. Images beat text. |
| Accessories vanish or people mix up | Use fewer subjects, and name what to keep. |
| Place appears on a screen or poster | Make it the scene's setting, and remove other locations. |
| Mannequin figures from a layout | Remove "render" and "mannequin", and make the layout photoreal first. |
| Edit returns the clip unchanged | Remove the preservation demands and state the edit plainly. |
| Swapped person looks pasted on | Match one frame with `edit_image`, then edit the clip with it as a guide. |
| Unwanted jump cut | Add "one continuous shot, no cuts", or make a shorter clip. |
| Dark scene comes back bright | Pass a dark still from `generate_image`. |
| Clip refused | Use a model whose limits it fits. |
