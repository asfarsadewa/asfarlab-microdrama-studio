# Production

This page is the method. It tells an agent and its owner how to make a microdrama series with the studio. Follow the steps in order. `series/unclaimed/` shows each step in a finished form.

The rule behind the method: video models do what you specify. They invent what you leave out. A shot that names its size, lens, move, landing frame and light source looks directed. A shot that says "cinematic" looks like stock footage.

Lint messages refer to sections of this page by name, for example "Linking shots" or "Keyframe placement".

## The format

- An episode is 60 to 90 seconds of vertical 9:16 video. It ends on one cliffhanger.
- An episode has 3 to 5 clips. A clip is one video-model render of 2 to 45 seconds.
- A clip is one scene: one place and one time. It holds 2 to 6 shots of 3 to 8 seconds each.
- A shot is one camera set-up inside a clip. The model cuts between the shots inside its render.
- A line is one piece of dialogue in a shot.

The owner can allow a longer episode with `max_seconds:` in `episode.yaml`. Write who allowed it in a comment beside it.

### Beat structure, about 75 seconds

| Time | Beat | Job |
|---|---|---|
| 0 to 4 s | Hook | An image and a sound that work muted. The title overlays the hook. Never open on a title card |
| 4 to 20 s | Re-orient | Where we are and whose problem it is. One line of dialogue, two at most |
| 20 to 55 s | Turn | A scene that changes the balance of power: a reveal, a lie or a choice |
| 55 to 72 s | Escalate | The consequence lands on someone the viewer cares about |
| 72 to 75 s | Cliffhanger | Cut on the question. Hold the answer for the next episode |

## Roles and gates

| Role | Owns | Signs |
|---|---|---|
| Owner (showrunner) | The bible, the threads and the outline | Outline approval, script lock, final cut |
| Writer (often the agent) | Treatments and scripts | Nothing. A writer proposes |
| Language reviewer | The naturalness of each line, in the dialogue language | `language_review:` in `episode.yaml` |
| Translator | One subtitle language | `status: reviewed` and `reviewer:` in `translations.<lang>.yaml` |
| Producer | Runs, budget and artifact approvals | `studio approve`, `studio deliver` |

One person can hold several roles. The agent holds none of the signing roles.

| Gate | Who | Recorded as | Enforced by |
|---|---|---|---|
| Outline approved | Owner | `status: approved` on the outline entry | `studio lint` warns on a script from a proposal |
| Script locked | Owner | `status: locked` and `locked_by:` | A paid `studio run` refuses an unlocked script. `--unlocked` allows a test render |
| Dialogue reviewed | Native speaker | `language_review:` | `studio deliver` |
| Subtitles reviewed | Each translator | `status: reviewed`, `reviewer:` | `studio deliver` |
| Artifact accepted | Director or producer | A QC pass, or `studio approve ... --by --role` | Each later stage |
| Final cut | Owner | `studio approve epNNN episode --by NAME --role showrunner` | `studio deliver` |

`studio ready epNNN` prints the whole checklist. `studio deliver epNNN --by NAME` refuses until each item passes. Then it writes `renders/<series>/epNNN/delivery/` with the files and `delivery.json`. That file records who signed what, with file hashes. Clips must be at `format.final_resolution` to deliver.

## The series as data

```
series/<id>/series.yaml                    premise, style, recipes, models, QC, budget, threads
series/<id>/outline.yaml                   acts and one entry per episode
series/<id>/cast/<character>.yaml          look, wardrobe, voice, approved sheets
series/<id>/locations/<location>.yaml      look, approved sheet
series/<id>/props/<prop>.yaml              look of a plot object, approved sheet
series/<id>/episodes/epNNN/episode.yaml    the script
series/<id>/episodes/epNNN/translations.<lang>.yaml   one subtitle language
series/<id>/episodes/epNNN/manifest.json   artifact states, hashes, takes, QC (written by the studio)
series/<id>/episodes/epNNN/decisions.jsonl approvals and rejections (written by the studio)
series/<id>/ledger.csv                     each paid call (written by the studio)
renders/                                   generated media. Git ignores it
```

`studio/schema.py` defines every field. Read it when this page does not answer a question.

Threads are the series' open questions. Each thread in `series.yaml` has an act window: `opens_act` and `pays_off_act`. A thread with `every_episode: true` and a `cue:` is the series' signature. Lint wants the cue word in each script.

## The episode lifecycle

The diagram shows every step, gate and paid call, and the move for each problem that review can find.

![How an episode is made](media/production-flow.svg)

1. Outline proposal. The writer adds an outline entry with `status: proposal`: a logline and thread beats.
2. Treatment. The writer develops the entry: questions, beats, scenes and the knowledge ledger.
3. Story review. The writer runs the story-reviewer agent on the treatment. The writer fixes its blockers.
4. Owner approval. The owner sets `status: approved` on the outline entry.
5. Script. `studio new N` scaffolds `episodes/epNNN/episode.yaml` from the entry. The writer fills it in.
6. Lint. `studio lint` until it shows no errors. Read each warning.
7. Fake run. `studio --fake run epNNN` proves that the pipeline runs. It is free.
8. Second story review. The story-reviewer agent reads the script.
9. Plan. `studio lines epNNN` makes the dialogue sheet. `studio plan epNNN` gives the cost.
10. Lock and go-ahead. The owner locks the script and approves the spend.
11. Render. `studio run epNNN`.
12. Review. `studio review epNNN` writes an HTML page. People watch and listen.
13. Approve. People accept or reject held artifacts and approve the final cut.
14. Deliver. `studio deliver epNNN --by NAME`.
15. Archive. If `archive.bucket` is set, a real run backs up the renders to Cloudflare R2. `studio archive epNNN` does it by hand.

### Before writing

Ask the owner what the files do not answer, in one message:

1. Which episode? Is its outline entry approved? Check with `studio board`. If the entry is a proposal or missing, write the entry first.
2. Is the previous episode locked? Its cliffhanger is the promise of your opening. A script on top of a draft can need a second rewrite.
3. Which threads move, and how far? Never close a thread before its act window.
4. Does the episode need a new character, location, costume or prop? Each one needs a paid reference sheet. Reuse the library where you can.
5. Who reviews the dialogue and the subtitles? This review is the slowest step.
6. May you spend money? The default answer is no.

Free commands: writing, `lint`, `plan`, `board`, `lines`, `status`, `review`, `ready` and each `--fake` run.

### The treatment

The outline entry grows from a logline into a treatment. Changes are free at this stage. Decide the polish here.

1. Questions. `question_in` is what the viewer wonders as the episode starts. It is the previous `question_out`. `question_out` is what the viewer taps "next" to answer. It must be a question. `feeling` is what the viewer feels at the cut to black.
2. Beat sheet. `beats:` has the hook, re-orient, turn, escalate and cliffhanger, each with its time window.
3. Scenes. `scenes:` has one entry per clip: who wants what, what turns, the emotional `value` shift ("hope → dread"), the reveal, `transition_in` and the `signature` image. The signature image is the frame that could be the thumbnail.
4. Viewer-knowledge pass. See below.
5. Notes rounds. Each round adds one line to `revisions:`, for example "r2 (owner): ...". The writer answers in the next round. Do not delete a line. The reasoning stays on record.
6. The owner sets `status: approved`. Only then write the script.

Lint checks the season shape. `question_in` must pick up the previous `question_out`. A thread beat outside its act window needs `early:` with the name of the person who agreed. An open thread untouched for more than 8 episodes is flagged as cold.

### The viewer-knowledge pass

The writers know the bible. The viewer knows only what was on screen. For each reveal, turn and reaction, ask one question. Has the viewer seen or heard the fact that this beat needs, in this episode or an earlier one?

- A character who recognises something lands only if the viewer saw it before, or hears it in that moment.
- A date means something only if the viewer knows what to compare it with.
- Fix each gap on screen with a line, an insert or a visible caption. If you cannot fix it, cut the beat.
- Write the result in the scene's `viewer_knows:`.
- Check the other direction too. Do not make the viewer wait for a character to learn what the viewer already saw. Dramatic irony is fine. Repetition is not.

Keep the knowledge ledger on each scene. Lint checks it.

- `shows:` lists the facts that the scene puts on screen.
- `learns:` maps a character id to the facts that the character finds out in the scene.
- `relies_on:` lists the facts that the scene needs. Write `fact` for the viewer. Write `character:fact` for a character.

Fact ids are short and kebab-case, for example `tag-in-nells-hand`. Reuse the ids of earlier episodes. Lint gives an error when a scene relies on a fact that was never shown, or was shown only later.

## Story the model can carry

An audience on a phone follows few ideas. A video model holds few objects. Write for both limits.

- Say every plot point aloud once. A character with a reason says it. An object is the proof or the echo. An object is never the only carrier of a plot point.
- Use one silent idea per episode, at most. Make it the cliffhanger if you can. Count the new ideas that a viewer must follow. Three is plenty for 90 seconds.
- Anchor every name. Tie a name to someone the viewer knows, in the same line. Re-anchor a name that the viewer has not heard in the last two episodes.
- Do not write self-introductions to people who know the speaker. The other person says the name.
- Pace by beats. Put silence before and after a key line. Give a reaction shot 3 to 5 seconds with no dialogue.
- Split a long scene into clips of about 35 seconds joined with `continuous`. Short clips render faster and fail less.
- Put each plot clue on something big and simple: a scar, a ring, a colour, a large word. A fine detail fails the judge and does not read on a phone. Test: does it read as a muted thumbnail?
- Do not put a plot clue in a coating or a stain on skin. The models turn it into gloves or paint.
- Fine visual matches do not survive the model or a phone screen. If a match matters, hold it in an ECU and say it in a line.
- Objects that change state break. A wrapped thing unwrapped, a box opened, a cloth unfolded: the model draws each shot's version on its own, and the versions rarely agree.
  - Show a plot object in one state per scene.
  - Or give it a prop sheet and describe its shape in each shot that holds it.
  - If the change is the point, stage it as one long take with `flow: oner`.
  - Avoid reveals that depend on what is inside something.
- Name props and marks in the action with the same words every time.
- Extras do not speak. Put a crowd's shout in the action. Only library characters have lines, so the voices stay consistent.
- Design scenes the model cannot get wrong. A video model is strong at two people face to face in one place, a single on a face, an insert and a phone call. It is weak at anything that depends on where people stand relative to each other: hiding, eavesdropping, reveals that depend on a sightline, someone who enters behind someone else, people who move round each other, and crowd geography.
  - Use one place per clip, and stage each shot face to face or as a single.
  - Let information travel by lines, phones, objects and reaction shots.
  - If the story needs a secret, carry it with a cut or a phone call, not with blocking. A character can ask afterwards. A call can deliver the news while the camera holds the face that hears it. Or the character can stay in plain sight, which is often stronger drama.
  - If blocking is unavoidable, follow "Line of sight and earshot".
- Write blocking the camera can see. "Her smile freezes" works. "She remembers her wedding" does not.
- Keep dialogue at 2.6 words per second or less in each shot.
- Do not ask for audio from a device in `sound:`. A phone, a TV or a radio makes the video model invent speech. Keep the device silent, or make its words a scripted line.

## Writing the script

`studio new N` makes the skeleton. Then write each clip:

```yaml
- id: c02
  location: lost-property        # a location id from the library
  transition_in: continuous      # how this scene arrives (see Transitions)
  flow: cuts                     # cuts | oner
  time_of_day: night, heavy rain
  wardrobe: {nell: counter}      # a wardrobe id per character in the clip
  sound: rain, the fluorescent hum
  light: one green-shaded desk lamp, warm; a cold fluorescent tube above
  palette: {main: teal shadow, secondary: lamp amber, accent: the red case}
  shots: [...]
```

And each shot:

```yaml
- id: s03
  seconds: 5
  size: cu           # ews ws mws ms mcu cu ecu ots two insert pov
  angle: eye         # eye low high overhead dutch
  move: push-in      # see Moves
  speed: slow        # slow measured fast
  move_to: Nell's eyes as she recognises the writing
  lens: portrait     # wide normal portrait tele
  recipe: reveal     # a series.yaml recipe; fills what the shot leaves empty
  camera: Nell close, the tag soft in the bottom of frame
  action: Nell stares at the tag, very still.
  characters: [nell]
  props: []          # prop ids whose sheets join this shot's keyframe
  keyframe: false
  lines:
    - who: nell      # a character id, or vo:<id> for a voice-over
      text: "That's my handwriting."
      delivery: barely aloud
      to: [jonah]
```

Each shot names its size, angle and move, and where the move lands. Each face gets a portrait or tele lens. Each scene names its feeling, its motivated light and its palette. Pick a recipe per shot. Give dialogue close-ups or over-the-shoulders.

Costumes hold across scenes without a time jump. Lint warns on a costume change without a dissolve, a fade or a new time of day.

Describe a costume's state in each scene. A costume described once as "rain-soaked" stays wet in every later scene. Keep the wardrobe entry neutral, and put the state in the action.

## Clips, flow and transitions

### Flow inside a clip

- `cuts` is the default. The model cuts between the shots like an edited scene. Lint flags jump cuts: two shots in a row with the same size, angle and characters. Change the size by one step or more.
- `oner` is one continuous camera move through all the shots. Lint wants a move in it.

### Long takes

In `flow: cuts` the model draws each shot again. An object, a costume or the layout of a place can change between shots. In a `oner` there is no cut, so the model moves what is already there. Use a long take where continuity is the point.

Use a oner for:

- An object that changes state: unwrapping, opening, handing over, putting on. This is the default for a plot object that is not in one state only.
- Arrivals and walks. The place stays one place. The walk gives the scene its pace and its silences.
- Beauty in motion. A slow arc round a lead keeps the face, and moving light on a face reads as more beautiful.
- A one-sided confrontation. The camera drifts from the speaker to the listener's face. The move replaces the reverse shot.

Keep cuts for:

- Back-and-forth dialogue of three or more exchanges. A oner cannot do over-the-shoulders, and lip-sync drifts over a long take. Split the scene if you must: the object business as a oner, the talk as cuts.
- Big contrasts of size. An extreme wide to an ECU needs a cut, or a slow push long enough to earn it.
- Anything you may want to trim. A oner has no coverage. A flaw anywhere fails the whole take.

Write a oner as the beats of one move. Give each beat its `move_to` and what changes. Each beat names its move, and each move has a motive: follow a person, track an object, drift to the face that reacts. Keyframe only the opening frame of a oner. A keyframe in the middle of a take is a fixed picture. The model must hit it, so the take jumps. Aim for one long take per episode. The hook is usually the wrong place for it, because the hook must land in 4 seconds.

### Transitions between clips

`transition_in` says how a scene arrives:

| Value | Picture | Sound | Use it for |
|---|---|---|---|
| `cut` | Hard cut | Short crossfade | A new place, on a strong image |
| `continuous` | Opens on the last frame of the previous clip | Short crossfade | The same place and moment in a new render |
| `match-cut` | Hard cut on a matching shape or motion | Short crossfade | A photo of a face to the real face. Say the match in the camera notes |
| `j-cut` | Hard cut | The new sound starts 0.8 s under the old picture | Sound that pulls the viewer into the next place |
| `dissolve` | 0.5 s cross-dissolve | Crossfade | Time passes |
| `fade` | 0.6 s dip through black | Crossfade | A chapter break |

A `continuous` clip opens on the last frame of the previous clip. The studio feeds that frame to the model. Write that frame: the last shot of the previous clip is the first picture of this one. A `continuous` clip needs no keyframe on its first shot. Lint warns if it has one.

`j-cut`, `dissolve` and `fade` render the incoming clip 1 second longer, with a quiet lead-in before Shot 1. The transition uses this handle, so the content still lands on time. A clip with a handle must stay at 44 seconds or less.

**Let scenes settle.** Abrupt scene changes lose the viewer: give them a moment to take in one scene before the next begins, above all when the place changes.

- End each scene on a held beat: its last shot holds 1.5 to 2 seconds after the last line or action. Never cut out on the last syllable.
- Open a new place on a settle: 2 to 3 seconds that say where and when (the place, the light, its sound) before anyone speaks. The establishing or beauty frame goes here.
- Bridge a change of location with `dissolve`, `fade` or `j-cut` (the new place's sound arriving first, such as a shutter or a phone chime). Use a plain `cut` between places only where the tension needs the jolt, and say why in a comment.
- Budget these seconds in the beats rather than squeezing the lines.

**Design each boundary as a pair of frames.** The last frame of one scene and the first frame of the next are seen together, so plan them together.

- Light does not jump unless story time does. If the light changes (blue dawn to gold noon), say that time passed, and use a `fade` or a slow dissolve through something neutral such as the sky or the water. Better still, end the first scene on the light turning.
- Share an element across the change: the same object, the same water, a similar size and screen position, or a sound. A close face cut to a wide landscape, or a dark room cut to sunlight, reads as a jolt.
- Before showing a cut, pull the boundary frames onto one sheet and look for jumps in light, colour, place, wardrobe and objects.

**Sound matches the picture.** The video model makes its own sound from the clip's `sound:` line, and it reaches for the commonest sound of the place. In one production a car leaving a village house, written as "a car engine starting beyond the gate", came out as a motorbike pulling away, because there the commonest engine is a motorbike.

- A sound that tells story (who left or arrived, and how) has its source on screen in the same clip, or it is left out. Do not hang plot on an off-screen sound.
- Name it so it cannot be mistaken: give the kind and its tells, plus a "no" for the likely mistake ("a heavy car door thudding shut, then a big car engine rolling off on gravel; no motorbike").
- Frames do not show sound. At the frame check, play each clip with a story sound and check it before showing the cut.

**Pedantic continuity.** Viewers notice small things, such as a stain or a drawing that changes shape between episodes.

- An object the viewer has already seen comes from its approved frame. Make a prop whose sheet is cropped from the frame where it first appeared, list it in `props:` on every later shot that shows it, and describe it in the same words. Never let the model redraw it from text. Props reach only the keyframe, which also makes them the safe way to show a person on a phone screen without drawing that person into the room.
- Places keep their neighbours. If a place was shown next to another, say so in the camera text of every shot that could show it, or the model invents something else. Fix a location file only between episodes, never under an approved one, because its hash is in their renders.
- Within one location across clips, keep the same background anchors in the camera text so a cut back does not jump.

Across episodes, the first clip of an episode can rhyme with the previous episode's last frame. Reuse the previous cliffhanger keyframe as a reference in that case.

## Camera grammar

### Lenses

| Lens | The prompt says | Use for |
|---|---|---|
| `wide` | 24mm, deep focus | Places, scale, a person small in the world. Never on a face, because it bulges faces |
| `normal` | 35mm | Walk-and-talks, follow shots, rooms with people |
| `portrait` | 50mm, shallow depth of field | Dialogue singles and two-shots |
| `tele` | 85mm, compressed, very shallow | Close-ups, over-the-shoulders, reaction holds, spying through foreground |

### Moves

| Move | What happens |
|---|---|
| `static` | The camera is locked off. The actors move |
| `push-in`, `pull-out` | The camera travels toward or away from the subject |
| `zoom` | The lens zooms. The camera stays in place. It looks flatter than a push-in |
| `pan` | The camera pivots left or right on the spot |
| `truck` | The camera slides sideways and keeps its angle |
| `tilt` | The camera pivots up or down on the spot |
| `pedestal` | The camera rises or lowers without a tilt |
| `track`, `follow`, `gimbal` | The camera travels with the subject |
| `orbit` | The camera circles the subject and keeps it centred |
| `crane` | A big vertical sweep |
| `rack-focus` | Focus pulls from one plane to another. The camera does not move |
| `dolly-zoom` | The vertigo effect. Use it once per episode at most |
| `handheld` | Chaos only |
| `whip-pan` | A fast blurred pan, for a transition or a shock |

Models confuse three pairs: push-in and zoom, pan and truck, tilt and pedestal. If a shot sets `move_to` or `speed`, the prompt uses the precise wording for the move.

Every move lands somewhere. `move_to` is the closing frame. Without it the model drifts, and the clip ends on nothing. Lint warns on a travelling move without `move_to`.

### Light and palette

Each light has a source you could point at: a window, a lamp, a phone screen, firelight, headlights, an overcast sky. Light with no source makes AI frames look plastic. Put the sources of the scene in the clip's `light:`. Put a shot's `light:` only where the shot differs.

The palette is a colour budget: one main colour, one secondary colour and one small accent. The eye goes to the accent. Give the accent to the thing that matters.

### Composition for the vertical frame

- Build layers. Put a foreground element, the subject in the midground and the place behind.
- Use a frame within the frame: a doorway, a window, gate bars.
- Keep the eyes in the upper third. Do not put tiny figures in dialogue.
- Show one moment per keyframe. See "Keyframe placement".

### Recipes: feeling to shot

`recipes:` in `series.yaml` maps a feeling to a shot grammar. A shot names one with `recipe:`. The recipe fills each empty size, angle, move, lens and speed of the shot. It adds its note to `camera`. A value that the shot sets wins. Write the feeling of the scene first. Then pick the recipe, and adjust.

| Recipe | Feeling | Grammar |
|---|---|---|
| `dread` | Something is wrong and nobody has said it | MCU, eye level, slow push-in, tele, face half in shadow |
| `reveal` | The viewer learns it with the character | CU, slow push-in, portrait. Start on the reaction |
| `secret-recognised` | Someone in frame knows more | MS, rack focus from the speaker to the face behind |
| `intimacy` | Two people closer than they should be | OTS, static, tele, warm practical light |
| `confrontation` | A power struggle in one room | OTS, static, portrait. The loser drops to a lower angle |
| `power` | This person owns the room | MWS, low angle, slow pedestal, symmetrical frame |
| `small-in-the-world` | Alone and outmatched | EWS, high angle, slow pull-out, wide lens |
| `longing` | Grief or memory | MCU, slow truck, tele, a foreground obstruction |
| `arrival` | Someone new enters the story | WS, follow from behind, then settle on the place |
| `chaos` | Control is lost | MS, handheld, fast |
| `cliffhanger` | The question lands on a face | CU, measured push-in, tele. Cut on the inhale |

The sample series defines a subset. Add the recipes that your series needs.

### Beauty shots

Much of the audience comes partly to look at beautiful things: the leads, the places and the light. List the leads in `series.yaml` under `beauty.leads`. From `beauty.from_episode`, each lead on screen gets at least one beauty shot per episode. Lint counts them.

- A beauty shot names a recipe with `beauty: true`. Examples:
  - `glow`: backlit, slow orbit, portrait lens.
  - `hero`: low angle, side light, slow push-in.
  - `turn-to-light`: focus through a soft foreground to a face that turns into the light.
- The shot sits inside the story moment: a look held, an arrival, a pause before a line. It never stops the story.
- Light is most of it: golden hour, backlight, rim light, haze, a lamp close to the face, rain on glass. Choose the time of day and the place for it in the treatment.
- Move slowly. Hold a beat longer than the plot needs.
- Compose for the vertical frame: face in the upper third, negative space of sky or water, a soft foreground.
- A beauty shot is a good keyframe. Anchor it with `keyframe: true` so the face holds.

**The featured leads get their best.** In Rawa Pening the view counts said it plainly: episodes without the female
lead front and centre were watched less. Good-looking people's charm is still what the audience comes for. List the
leads the audience comes for most under `beauty.featured` (from `beauty.featured_from`). Each episode one of them is in
gives her **her best shots**: at least two beauty shots, one of them keyframed so the face is designed and holds. Put
her in the best light the scene has, give her the held close-up, and let her be the last image of her scene when the
story allows. She is front and centre in her scenes, never a shoulder at the frame edge. Lint counts it. When an
episode's outline leaves her out, find the story reason to bring her in (a cold open, a tag) before writing it.

### Linking shots

In a `flow: cuts` scene, each cut needs a reason that the eye accepts. Use at least one link. Say which link in the incoming shot's `camera`.

- Carry an element. The same lamp, curtain or object is in the foreground of both shots.
- Cut on action or sound. Cut on the lift, the ring or the first word of a line.
- Eyeline and reverse. Show the look, then the object, then the reaction. Match the screen direction.
- Replace the cut with one move. Rack focus or tilt from the object to the face. One shot then gives the reveal and the reaction.
- Vary the move. Do not restart the same move on a new subject. Lint warns on push-in after push-in.

Between scenes, the link is `transition_in`.

### Timing

- Make a shot long enough for its line and the reaction. Hold reactions a beat longer than feels safe.
- If there is music, cut on the beat. One beat is 60 divided by the BPM, in seconds.
- In the hook, nothing important lasts less than a second. The first frame already shows the face or the object.

### Line of sight and earshot

A character who hides, lurks or eavesdrops must be out of the line of sight of every other character in the
scene. A secret call or a whisper happens out of earshot. An open room hides no one: a pillar beside the table
is in plain view. Hide people in the dark (an unlit doorway seen against bright day), behind a wall or a closed
screen, or put them somewhere else. Write the sightline into the shot: who has their back to whom, and what
stands between them. Then ask: would a smart character really do this here, in front of these people?

Never film the watched character from the hider's position. A rack focus or a push past the hider's shoulder
makes the hider the camera, and the video model has the watched character look into the lens, straight at the
hider. Keep them in separate shots joined by a cut: the hider alone in his hiding place, then the others in a
frame with no hider in it and no eyeline toward him. A continuous transition that opens on the hider's frame
carries him into the next clip, so open that clip on a cut.

The judge does not catch this. It scores the frame, not the logic. A sample production re-rendered four clips
because a schemer lurked in his father's sight and made a secret call within earshot.

## Keyframe placement

A keyframe is a still image that the video model starts the shot from. Each take costs money and a judge pass. Keyframes can cost as much as the clips. Spend them where the model cannot do the job alone.

What production data shows:

- Faces: keyframes add nothing. The character sheets carry the faces. Identity scores stay the same with or without a keyframe.
- Plot objects: keyframes add everything. An object matched its prop sheet in each keyframed shot. Text alone did not get it right.
- Designed images: keyframes add everything. Examples are a portrait, a written note or an overhead pattern. The model does not invent these from a sentence.
- The opening of a new place or time: keyframes add a lot. The opener fixes the light, the palette and the blocking for the whole scene.

Per clip, in this order. Stop when the reasons run out, usually after one or two:

1. The opener, if the scene starts a new place or time. Skip it if the clip arrives `continuous`. Skip it on a hook that must move in the first second.
2. The plot object or the designed image that the scene turns on, as an insert or ECU with `props:`. In a oner, put the object in the opening frame.
3. A lead's beauty frame, if the lead's best moment of the episode is in this scene. Use one per lead per episode.

Never keyframe dialogue coverage (singles, over-the-shoulders, reactions). Never keyframe a scene that continues in the same place from a keyframed scene. Never keyframe the middle of a oner. Lint warns above three keyframes in a clip.

One moment per keyframe. A keyframe is one photograph. If the action spans several beats, set `keyframe_moment` to the single instant that the keyframe shows. That instant is the start of the shot, because the video animates from it. Put composition notes in `keyframe_notes`.

A prop's `props:` reach only the keyframe. A shot with `props:` and no keyframe ignores them. Lint warns.

## The library: reference sheets

Each character costume, location and plot object needs an approved reference sheet before a real run. The sheets keep a face, a room and an object the same across hundreds of shots.

```bash
studio sheet character nell --wardrobe counter
studio sheet location lost-property
```

Each command is paid. It writes a candidate. A person picks one and sets its path in the YAML:

- A character: `sheets: {counter: cast/sheets/<file>.png}`. A `sheet:` path is the fallback for any wardrobe.
- A location: `sheet: locations/sheets/<file>.png`.
- A prop: `sheet: props/sheets/<file>.png`. A prop sheet is often a frame cropped from an approved render.

A new costume starts from an approved sheet of the same character. The face then stays one person. `--like` names a different identity sheet.

Write a plot object's shape into its `look:` and into each shot that holds it.

## Dialogue, the written form and the spoken form

The script keeps the written form of each line in `text:`. Subtitles use the written form. Some languages are said differently from how they are written. The voices then need the spoken form in `say:`. TTS and the video model receive `say:` if it is set, else `text:`.

Dialogue is a draft until a native speaker reviews it. `studio lines epNNN` writes a review sheet. It shows each line with its speaker, listeners, written form, spoken form and delivery. The producer sets `language_review:` after the review.

Do not change the spelling of a line to match a transcript. Pronunciation differs from spelling.

If a voice mispronounces a word twice, change the word. Do not respell it a third time.

### Language packs

A language pack tells the studio what the models get wrong about one language. It lives in `studio/languages/<code>.py` and exposes `PACK`. A pack provides:

- `suggest_say`: the spoken form for the voices, if the written form misleads them.
- `phonetic`: a spelling in which to compare a transcript, if the transcriber writes what it hears.
- `negations`: words whose loss reverses the meaning of a line. A dropped negation fails the line.
- `tells`: words of a neighbouring language that the models slip into. A tell warns the reviewer.
- `needs_say`: lint wants a `say:` on each line.
- `subtitle_note`: what a subtitle translator must carry over, such as terms of address.

A language without a pack gets the neutral pack. Its lines are spoken and compared as written. English and Indonesian get a built-in list of negations.

Javanese is the shipped example, in `studio/languages/jv.py`. Javanese is written one way and said another. Voices read written Javanese with the vowels of Indonesian. The pack suggests a `say:` for each line, compares in a phonetic spelling and catches Indonesian slips. It keeps two word lists: `KEEP` for words said as written, and `SAID` for spoken forms that the rule cannot derive.

To add a pack:

1. Copy `studio/languages/jv.py` to `studio/languages/<code>.py`. Keep only what the language needs.
2. Register it in `_PACKS` in `studio/languages/__init__.py`. Add its name to `NAMES`.
3. Add tests for its `suggest_say` and `phonetic`.
4. Ask a native speaker to check the rules on real lines.

### Voices

Each character has a `voice:`. With `provider: model`, the video model voices the character inside the clip. With `provider: gemini-tts`, the voice stage speaks each line first with a fixed `voice:` id. The clip then receives the dialogue track as a reference.

## Silence as a beat

If silence carries a beat, set `silence: true` on the shot. The model's audio does not fall silent on cue, so the edit mutes it. The muted window is the shot's place between its neighbouring lines, mapped onto where those lines were heard. It never covers a line. Also write the silence into the clip's `sound:`, so the render does not fill it with music.

## Running the pipeline

```bash
studio lint                                  # every script and the outline (free)
studio plan ep001                            # what a run makes now, and its estimated cost (free)
studio --fake run ep001                      # the whole pipeline with fake providers (free)
studio run ep001                             # voice, keyframes, video, assemble (paid)
studio run ep001 --stages keyframes          # one stage
studio run ep001 --resolution 1080p          # the final resolution
studio run ep001 --subs id,zh                # subtitle languages for this run
studio status ep001                          # each artifact's state and QC result
studio review ep001                          # the HTML review page
studio approve ep001 clip/c03 --by NAME --role director --note "slight hand glitch, acceptable"
studio reject ep001 keyframe/c01/s01 --note "the tag is not legible"
studio run ep001 --rejudge                   # re-score held takes with the current judge; renders nothing
studio translate ep001 --lang zh             # a machine draft of missing or stale subtitles (paid, small)
studio costs --by-stage                      # spend from the ledger
studio archive ep001                         # back up renders/ to R2
studio restore ep001                         # download each file that the manifest names
```

Global options come before the command: `--series series/<id>` and `--fake`.

The stages always run in order: `voice`, `keyframes`, `video`, `assemble`.

| Stage | Input | Output | Automatic QC |
|---|---|---|---|
| `voice` | Lines of characters with `provider: gemini-tts` | One WAV per line, one dialogue track per clip | Transcribed and matched to the script, one speaker, no doubled take |
| `keyframes` | Shots with `keyframe: true`, approved sheets | One PNG per shot | The judge scores identity, wardrobe, setting, action and artifacts against the sheets |
| `video` | Keyframes, sheets, the dialogue track | One MP4 per clip | Duration, audio, resolution, black and frozen frames, each line heard, the judge |
| `assemble` | Approved clips, timings, translations, music | A clean master, one share MP4 and SRT per subtitle language | Length, loudness, true peak, share size |

The draft resolution is the default for `run`. Render the final resolution before delivery.

The studio also makes songs and music videos: `studio song <id>` and `studio mv plan|run|cut|approve|reject <id>`. A music video renders its clips with the same pipeline and cuts them to an approved song.

### Takes

Each generation is a take. The manifest records a take when it is paid for. The judge scores it afterwards.

- A provider error costs no attempt.
- A crash or a judge outage after a paid render loses nothing. The next run judges the take on disk.
- A re-roll never overwrites an earlier take.
- The studio writes each fal job to `renders/.fal-pending.json` before it polls. A process killed mid-render resumes the same job. It does not pay twice.

### Caching by content hash

Each artifact stores a hash of everything that made it: the prompt, the bytes of each reference file, the model and the settings.

- A repeated run skips each artifact that is unchanged and on disk. `studio run` is safe to repeat. It resumes after a crash.
- A fresh clone has the manifest without the media. It regenerates the media. It does not trust the records alone.
- A change to one line re-renders only that clip. A change to a character's look re-renders each shot with that character.
- Each stage computes the hash that its inputs should have. A clip from an older script is `stale`. It blocks `assemble`.
- `studio plan` and `studio status` show `new`, `stale`, `missing`, `needs-review`, `done` and `approved`.

A prompt change in `studio/prompts.py` changes hashes. Say in the commit which artifacts re-render.

### Budget guard and ledger

Each paid call goes into `series/<id>/ledger.csv` at the provider's listed price. A run stops before it goes over `budget.per_episode_usd`. `--allow-over-budget` lets it continue. The listed prices are estimates. Reconcile them each month against the provider dashboards. `studio costs` sums the ledger.

### Long renders

A 45 second clip can take more than 40 minutes to render. The fal client waits up to 90 minutes for a render, and up to 2 hours in the queue.

Detach a long real run from the agent's shell. An agent's background jobs can be killed when its session ends. In bash:

```bash
setsid nohup studio run ep002 > renders/ep002-run.log 2>&1 &
```

Read the log to follow it. If the process dies, run the same command again. The pending-job file resumes each fal job.

## Quality control

Automation catches what it can measure. People judge what matters. Both are required. The thresholds are in `series.yaml` under `qc:`.

| Artifact | Check | Fails when | Severity |
|---|---|---|---|
| Script | Structure, references, durations | Unknown cast or location, clip outside 2 to 45 s, episode outside 60 to 90 s | Blocks |
| Script | Dialogue density | More than `max_words_per_second` in a shot | Warning |
| Script | Threads | A beat before `open`, a thread opened again, a beat after `close` | Blocks |
| Translations | Coverage and freshness | An untranslated or stale line | Blocks that language only |
| Voice line, clip | Text | Similarity to the script below `line_min_similarity` (0.85), compared as spelled and in the pack's phonetic form | Blocks |
| Voice line, clip | Negation | A negation of the script is missing from what was heard | Blocks |
| Voice line, clip | Tells | Words of a neighbouring language where the script has none | Warning |
| Voice line | Doubled take | Longer than 0.9 s per word plus 1.5 s, or more than one voice | Blocks |
| Keyframe | Judge against the sheets | Mean below `keyframe_min_score` (4.0), or any score of 2 or less | Blocks |
| Clip | Technical | Duration off by more than 0.6 s, no audio, black over 0.6 s before the end | Blocks |
| Clip | Technical | Frozen over 2 s, resolution below target | Warning |
| Clip | Dialogue | A scripted line not found in a blind transcription | Blocks |
| Clip | Voices | One character in two voices, or two characters in one voice | Warning |
| Clip | Judge with the same sheets and keyframes as the video model | Mean below `clip_min_score` (3.5), or any score of 2 or less | Blocks |
| Keyframe, clip | Borderline verdict | A mean within 0.5 of the mark, or a score of 2 or 3 | The judge asks twice more and takes the median |
| Episode | Final | Loudness outside -14 ±1 LUFS, true peak above -1 dBTP, share file over 10 MB | Blocks |
| Episode | Subtitles | Faster than 20 characters per second (Chinese 9), longer than 84 characters (Chinese 32) | Warning |

The transcription is blind: the transcriber never sees the script. The studio aligns the result itself. A transcriber often splits one line into two or three segments, so the alignment joins up to three consecutive segments.

The judge scores hands-and-object inserts without wardrobe. An insert or ECU shows no costume, so a wardrobe score would hold a good take.

What the automation cannot judge: whether a scene plays, whether the acting reads, whether the dialogue sounds natural, and whether the subtitles carry the register. A TTS voice can add a word and still pass the similarity check. A voice can swap a word for one from a neighbouring language. The human gates exist for these.

### Re-roll policy

- The studio makes up to `qc.max_attempts` takes (3) per artifact per round. It keeps the best take. Each re-roll receives the problems of the earlier takes as "avoid: ...".
- After that, the artifact is `needs-review`. Nothing downstream uses it until a person runs `studio approve` or `studio reject`.
- Each decision goes into `episodes/epNNN/decisions.jsonl`. The record has the person (`--by`, default `$STUDIO_USER`), the role and the input hash. It also has the sha256 of the approved file.
- A file changed after approval blocks the later stages. An approval of an artifact from an older script is refused.
- Prefer a fix to the input: a clearer action, a shorter line, a better keyframe. A rejected prompt usually fails the same way again.
- Track the re-roll rate per stage in `ledger.csv`. A stage above about 30% has a prompt or format problem.

### The delegate rule

The owner can let production accept some held work without a person, so the line does not stop overnight. Set it in `series.yaml`:

```yaml
delegate:
  who: production (agent)
  set_by: the owner, with the date
  may_accept_held: true
  mean_margin: 0.5
  you_review: the final cut
```

The rule is off until `set_by` is filled. Only the owner fills it. Under the rule, the studio can accept a held take. The only failure must be a judge mean within `mean_margin` under the pass mark. A score of 2 or less, a technical failure or a dialogue failure still waits for a person. The studio logs each acceptance as the delegate's decision. The owner reviews the final cut instead.

### Human review checklist

Owner or editor:

- [ ] The hook lands in the first 3 seconds with the sound off. Most viewers start muted.
- [ ] Each scene turns. Someone wants something, and something changes.
- [ ] The cliffhanger asks a question that the next episode answers or deepens.
- [ ] Faces, marks and plot objects hold across clips and against the previous episode.
- [ ] No uncanny moments: hands, teeth, eyes, objects that morph between cuts.

Native speaker, with sound on:

- [ ] Each line is natural, in the right register for who speaks to whom.
- [ ] No slips into a neighbouring language. No added words that change the meaning.
- [ ] Names and terms of address are pronounced right.

Each translator:

- [ ] Subtitles fit on screen and stay up long enough to read.
- [ ] The register carries over, for example terms of address and formal or informal "you".
- [ ] Set `status: reviewed` and `reviewer:` in the translations file.

## Subtitles are a delivery directive

`subtitle_languages` in `series.yaml` is the default. `studio run ep001 --subs id,zh` overrides it for one run. The edit burns subtitles in at `assemble` only. A new language for a finished episode costs one encode and no generation.

A language whose translations are missing or stale is skipped with a message. It never blocks the other languages. A translation is stale if the line changed after the translation.

The share file shows the original line above the translation. The edit wraps Chinese, Japanese and Korean lines itself. These lines have no spaces where the subtitle renderer can break them.

`studio translate epNNN --lang zh` writes a machine draft with `status: machine-draft`. A translator reviews it. Then the translator sets `status: reviewed`.

## Before hand-over

A script is ready for the owner if:

- [ ] `studio lint` shows no errors for it, and each outline beat is in the script.
- [ ] It opens on the promise of the previous cliffhanger. It ends on a new question.
- [ ] The viewer-knowledge pass is done.
- [ ] The story-reviewer agent read the script, and its blockers are fixed.
- [ ] Each clip has a keyframe or a `continuous` opening, a transition and a camera on each shot.
- [ ] The series signature cue is in the script.
- [ ] `studio --fake run epNNN` completes.
- [ ] `studio lines epNNN` made the dialogue sheet for the native speaker.
- [ ] `studio plan epNNN` gave the estimate. It is in the hand-over note, with each new sheet that the episode needs.

The hand-over note has these parts:

- A summary and the thread beats that moved.
- Your assumptions.
- The new library items.
- The lines for review.
- The cost estimate.
- What needs a person.

## Known traps

| Trap | Fix |
|---|---|
| A two-pass x264 encode hung with no error | The share encode is single-pass CRF with a bitrate cap. Each ffmpeg call has `-nostdin` and a timeout |
| TTS with natural-language instructions spoke the line twice, in two voices | Send the bracketed style-tag format: `[Style: ...]`, then the line |
| Voices read a language with the vowels of a neighbouring language | Give each line a spoken form in `say:`. A language pack suggests it |
| A voice kept mispronouncing one word after two respellings | Replace the word |
| A transcriber split one line into several segments | The alignment joins up to three consecutive segments |
| A long video render ran past 40 minutes | The render timeout is 90 minutes |
| A background render died with the agent's session | Detach long runs with `setsid nohup` |
| A plot object drawn without its reference sheet changed shape between shots | Give the object a prop sheet. Put it in a keyframe with `props:` |
| An object that changes state came out different in each shot | Show one state per scene, or stage the change as a oner |
| A costume described as rain-soaked stayed wet in every later scene | Describe the costume's state per scene in the action |
| A `continuous` clip opened on a frame that the writer did not plan | Write the last frame of the previous clip as the first picture of the next |
| A hands-and-object insert was held for "wardrobe not visible" | The judge scores inserts and ECUs without wardrobe |
| A fine detail clue failed the keyframe judge again and again | Put the clue on something big and simple |
| A skin coating rendered as gloves | Do not carry a clue in a coating or a stain |
| Sound that asked for a phone's audio made the model invent speech | Keep devices silent, or script their words as lines |
| The model's audio did not fall silent on cue | Set `silence: true`. The edit mutes the window |
| Long CJK subtitles ran off the screen | The edit wraps CJK lines at about 15 characters |
| The judge sometimes wrapped its JSON in a list | The studio unwraps it |
