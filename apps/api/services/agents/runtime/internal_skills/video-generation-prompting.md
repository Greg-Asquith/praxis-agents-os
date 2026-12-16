---
name: video-generation-prompting
human_name: Video Generation Prompting
description: Use when writing or troubleshooting prompts for generate_video or edit_video: text-to-video, reference images and character sheets, keyframes, video editing, character swaps, motion reference, 3D previs, multi-clip stories, on-screen text, sound, and input preparation.
---

# Video generation prompting: best practices

A practical guide to writing prompts for `generate_video` and `edit_video`, organised by mode. Use it alongside `internal-video-creation-and-editing` (which covers workspace workflow, cutting, captions, checking clips with `ask_video`, and reporting).

## 1. General principles (all modes)

### Referring to media

- On models that use tags (such as Muse Video 2), name each attached input by its case-sensitive tag (`@Image1`, `@Video1`, `@Audio1`) and **say what it is for**: "the man from `@Image1`", "the camera move of `@Video1`", "the voice of `@Audio1`". Tags count from 1 in the order each type is attached. Never use a tag for media you did not attach.
- On other models, name inputs clearly by order ("the first image", "the second clip") and state each one's role.

### Describe only what should be seen and heard

- Describe only what appears on screen and sounds in this clip. Production notes such as "add a title card later", "narration goes here", or "trim this part" get rendered into the video.
- Prefer positive phrasing ("in a blue suit" rather than "not in her scrubs"). Naming an unwanted item can make it appear.

### Sound

- Characters can speak even when the prompt has no dialogue. If you want no speech, write "no speech".
- If you want no music, write "no music". Models still ignore this occasionally, so when silence matters, replace or remove audio afterwards.
- Add sound restrictions only when you actually need them.

### On-screen text

- Quote every required word in the prompt, including headings, prices, numbers, and labels, even when a reference image already carries the lettering. Leaving wording open ("a menu") produces invented or smudged text.
- Name the surface each text block sits on, the reading order, and important line breaks. Keep text large enough to read at output resolution, and name surfaces that must stay blank.
- With a reference image, check its lettering first, name it by tag, repeat the exact words, and state that lettering stays unchanged through camera moves, tilts, and occlusions.
- Example: `Use @Image1 for the sign's layout and existing lettering. The sign reads exactly "TODAY'S SPECIAL: TOMATO SOUP $8". All lettering is already printed before the shot begins and remains unchanged as the camera tilts down and back up.`
- Check spelling across motion with `ask_video`. If errors remain, use a reference image with verified lettering or add text overlays with `cut_video_clips`.

### Clip length and takes

- About 10 seconds is the sweet spot for quality and prompt-following.
- Longer single takes avoid seams for **one continuous action with few beats**, but follow detailed scripts less closely (dropping shots, adding cuts, or reordering events). Split into ~10-second clips when a scene has many beats or parts you may want to regenerate.
- Results vary across runs. Do not judge a prompt from one take while tuning, but remember every extra take costs a full paid generation (ask before spending on extra takes).

### Preparing input videos

Before sending a workspace clip as a reference or edit source, verify it meets the chosen model's input rules (for example, Muse Video 2 requires MP4 or MOV, exact 720p dimensions, 24 fps, no rotation flag, 4 to 30 seconds total). Prepare once with `cut_video_clips` rather than re-encoding repeatedly:

- **Rotation and shape:** burn phone rotation into pixels rather than dropping the flag. Match the model's supported aspect ratio; if close (within about 5%), scale to cover and centre-crop, otherwise decide whether to crop or pad with black.
- **Audio:** align audio to the first frame in stereo. Avoid trailing silence at the end of a clip you plan to continue, because silence can bleed into the next shot.

## 2. Text to video

- **One idea per clip.** Keep each clip to one clear action or short sequence of beats; split long scripts across clips (Section 9).
- **Keep the person's wording.** Send their prompt largely as written rather than heavily rewriting it; over-rewriting often lowers quality.
- **Long clips (about 20 seconds or more) can insert a jump cut.** If you need one unbroken shot, write "one continuous shot, no cuts" and check the result.
- **Dialogue:** put spoken lines in quotation marks with the speaker named. Include each line once.
- **Darkness and silhouettes:** video models add fill light. To lock a dark or high-contrast look, generate a keyframe with `generate_image` first and pass it as a reference (Section 3).
- **Props and action continuity:** objects can vanish from hands and damage can reset after cuts. Name every held prop, restate damage or changes at the start of each shot, and break fights or chases into short shots.
- **Camera:** match camera motion to action. A "static camera" on a fast sprint rarely works, and rapid camera movement reduces fine detail.

## 3. Reference to video (images)

### Character and product sheets

Use a multi-angle sheet rather than a single photo; single photos lose graphics, engravings, and back details first.

| Reference | Useful views |
| --- | --- |
| Character | Front, side, and back; a three-quarter view helps. Add a clear face close-up when facial likeness matters. |
| Facial acting in close-up | Expression close-ups of the same character. |
| Product or detailed prop | Front, side, back, and top, plus close-ups of graphics, engravings, patterns, or materials. |
| Animal, creature, or stylised subject | Consistent views showing intended anatomy, markings, and art style. |

Make sure every view, keyframe, and text description agrees. Images outweigh contradictory text, and a conflicting keyframe can override a sheet; fix conflicting images with `edit_image` first.

### Naming subjects and reference counts

- On first mention write "Name from `@ImageN`" (for example, "Maya from `@Image1`"), then use the name normally. Avoid bare tags as nouns ("`@Image1` pours tea").
- For non-human characters (mascots, creatures), state an explicit size ("a 3.5-foot living character") and avoid words like "plush", "toy", or "small" unless intended.
- Count uploaded images separately from identities: one four-panel sheet shows one identity, while a crowd photo holds many.

| Situation | Planning guidance |
| --- | --- |
| Fine details matter | Aim for about 10 or fewer references of distinct subjects. Name must-keep accessories, graphics, and objects. |
| Groups of 3 or more people | Check every person's details. Above about 12 people faces and accessories drift more; around 15+, also check for missing or duplicated people. |
| Near the image cap | Character sheets and keyframes all count toward the model's `image_file_ids` limit (up to 20 on Muse Video 2). |

- For large casts, use checked keyframes with explicit positions and actions. Keep requested whole-group shots rather than splitting crowds; repair keyframes instead.
- Check identity (faces, outfits) and fine details (accessories, logos, object counts, creature markings) separately across motion.

### Style, keyframes, places, and layouts

- **Style:** a sheet carries its art style. In mixed-style casts, keeping each subject's own style is more reliable than forcing a shared restyle. Always check identity after restyling.
- **Keyframes:** assign each keyframe's role (opening, closing, intermediate with approximate timestamp, or shot opening such as `Shot 2 opens on @Image4`) and describe motion between frames. Build keyframes from the same character sheets. Treat prompted timestamps as guidance, not exact frame locks.
- **Places and reference videos:** explicitly assign a place image as the setting (`The whole scene takes place in @Image4`), or it can render as a poster or screen. Give each reference video its own shot and role (`Shot 2 recreates the setting, framing, and camera move of @Video2`) and check that people from the source video did not replace the cast. Avoid competing location cues.
- **Layouts:** call a rough blocking image "a layout" and ask for photorealism repeatedly. Avoid "Blender", "render", "mannequin", or "placeholder" (which produce mannequin figures). Never pair grey-background sheets directly with a rough layout; convert the layout to a photoreal keyframe with `edit_image` first.

## 4. Audio references (voice, dialogue, songs)

Where a model or workflow accepts audio references (`@Audio1`, and so on) or copies audio from `@Video1`:

- **Bind each voice:** name speaker, voice reference, and exact words together (`Maya from @Image1 speaks with the voice of @Audio1 and says, "Welcome back."`). Without scripted words, the model can repeat the sample's words.
- **Voice cloning:** let the audio carry the voice and omit voice adjectives ("deep baritone"). Clips of about 10-12 seconds match best. For two similar voices, generate one speaker per clip and join them, or swap reference order if forced into one clip.
- **Copying a soundtrack exactly:** place one of these lines on its own final line (replace `{source}` with `@AudioN` or `@VideoN`; new clips and edits only, not extensions):
  - `Copy the audio from {source} exactly without any changes.`
  - `Keep {source}'s original audio unchanged.`
  - `Preserve {source}'s original audio unchanged.`
  - `Use {source} as the unaltered soundtrack.`
- Prefer uncompressed WAV (48 kHz) where available, and remux the original track in post for full fidelity. Timestamped lines ("0.0-2.4 s: ...") help lip sync and speaker assignment.
- **Off-screen speech:** silence off-screen voiceover in input clips and ask for a closed mouth during those beats so characters do not lip-sync narration, then restore the track afterwards.

## 5. Video editing (`edit_video`)

- **State the edit plainly** ("make the jacket red", "replace the dog with a cat"). Avoid stacking preservation demands ("preserve 100%, ONLY change X"), which often return an unchanged clip. If a clip returns unchanged, drop preservation wording first, then describe the target scene.
- **Restyle versus continue:** when combining a source video with reference images, state explicitly `restyle @Video1, do not continue it`.
- **Keeping audio:** during visual-only edits, end with an audio-copy line from Section 4 naming `@Video1`. Omit it when the edit adds or alters sound.
- **Hard edits and character swaps:** try one `edit_video` pass first. If a swap looks pasted on (mismatched lighting, grain, or sharpness) or a complex spatial edit fails, fix one frame with image tools first:
  1. Extract or generate a clean typical frame (`generate_image_from_video`).
  2. Edit that frame with `edit_image` to match the clip's light, colour, sharpness, depth of field, and camera distance (passing the swap reference too).
  3. Use that edited frame as a reference or guide image with `edit_video` (or alongside the original photo, clearly stating each image's role).
- **Subtitles and short shots:** ask to remove burned-in subtitles in the prompt rather than blurring them beforehand. When cutting a shot to meet a minimum length, stop just before the next cut so a stray frame does not trigger an extra cut.

## 6. Motion reference (dance and performance transfer)

- Name each reference's role clearly (`the dance from @Video1`, `the person from @Image1`) and keep the prompt short.
- Frame the full body in the driving video: pad to a supported aspect ratio rather than cropping.
- Clear, well-framed driving footage transfers far better than busy or unusual footage. When accuracy matters and cost is agreed, generating multiple takes (up to about four) beats heavy prompt rewrites.

## 7. 3D previs (blockout) to video

When using a rough 3D blockout (`@Video1`) for camera, blocking, and timing:

| Previs style | When to use |
| --- | --- |
| Camera only (set, no figures) | Only camera path and framing matter. |
| Simple coloured shapes (one colour per subject) | Camera, positions, and timing matter more than exact poses. |
| Posed mannequins or rigged figures | Exact body movement matters (fights, dance, stunts, prop handling). |

- Keep each previs piece to **10 seconds or less**, ending on a cut, and hold individual shots for at least 3 seconds (very quick cuts get skipped). Longer clips drift in timing.
- Generate longer sequences as ~10-second pieces with the same reference images and `"no music"`, then join with `cut_video_clips` and add music once.
- State what `@Video1` supplies ("the camera, positions, and timing of `@Video1`") and map every shape ("the red capsule is Maya from `@Image1`"). Spend prompt words on look, expression, dialogue, and sound rather than narrating the camera move. Mark or state which way shapes face.

## 8. Extending a video

When continuing a clip from its final frame (where supported):

- **Pass character sheets on every clip**, even for characters already on screen, to prevent drift.
- **Plan the scene ahead:** clip 1 must already contain props clip 2 interacts with. Keep the aspect ratio fixed across the chain.
- **Use fewer, longer extensions:** every handoff slightly dulls high audio frequencies and shifts colour. Replace music across the joined sequence in post for a consistent score.
- **Refer to the clip as "the previous video"** (never `@Video1`, which names `reference_videos`). For scene changes, start with `Hard cut to ...`; for continuous action, write `Continue seamlessly ...` and do not also attach the previous clip's last frame as an image reference.
- **Joining clips:** join at the prepared 24 fps 720p output size, match colour standards (for example BT.709; convert phone HDR to SDR before sending), and avoid silence gaps at audio joins.

## 9. Long videos and multi-clip stories

| Target length | Approach |
| --- | --- |
| Up to ~12 s | Generate in one take. |
| ~13-29 s, no dialogue | Generate in one take (splitting usually looks worse). |
| ~13-30 s, with dialogue (or ~30 s) | Generate in one take, review with `ask_video`, and repair the second half only if needed. |
| Over 30 s | Generate a 20-30 s opening, then continue in 8-10 s segments. |

- **Repairing a late breakdown:** keep the good opening by cutting at a natural audio pause (never mid-word), regenerate only the remainder with the original wording for that part, join with `cut_video_clips`, and keep the repair only if it beats the original (no seam jump, cut-off speech, or volume jump).
- **Recurring characters:** create a character sheet per character first and attach it on every clip. For a character returning after other scenes, attach a sharp frame from their earlier clip alongside their sheet. Keep loudness consistent with `cut_video_clips` and avoid repeated re-encodes.
- **Quick-cut sequences:** at ~1.5 seconds per shot, aim for 16 or fewer shots per request so subjects are not omitted.

## 10. Quick troubleshooting

| Symptom | Fix |
| --- | --- |
| Unwanted speech | Add `"no speech"`. |
| Music plays despite `"no music"` | Replace or strip audio in post. |
| Garbled text on signs or pages | Quote exact words in the prompt (even with a reference image), or overlay text with `cut_video_clips`. |
| Subject misses reference | Fix conflicting images first; images beat contradictory text. |
| Accessories vanish or crowds mix up | Stay near <= 10 distinct subjects where detail matters, name must-keep items, use checked keyframes, and keep group shots intact. |
| Place appears on a screen or poster | Assign it explicitly as the scene's setting and remove conflicting locations. |
| Mannequin people from a layout | Remove "render/mannequin/placeholder" wording and make the layout photoreal first with `edit_image`. |
| Edit continues clip instead of restyling | Write `"restyle @Video1, do not continue it"`. |
| Edit returns an unchanged clip | Remove `"preserve 100%, only change X"` wording and state the edit plainly. |
| Swapped person looks pasted on | Edit one key frame with `edit_image` to match lighting and grain first, then animate with `edit_video`. |
| Audio changed in a visual-only edit | End the prompt with `Keep @Video1's original audio unchanged.` or remux original audio. |
| Unwanted jump cut in a long clip | Add `"one continuous shot, no cuts"` or use shorter clips. |
| Dark scene comes back brightly lit | Lock the look with a dark keyframe from `generate_image`. |
| Props vanish or damage resets in action | Name held props, restate changes per shot, and shorten shots. |
| Previs drifts or skips quick cuts | Keep previs pieces <= 10 s ending on a cut, hold shots >= 3 s, and mark shape fronts. |
| Input video refused | Check model limits (24 fps, exact 720p size, 4-30 s, no rotation metadata on Muse Video 2) and prepare with `cut_video_clips`. |
