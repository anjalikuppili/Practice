# PyLearn Module Architecture Guide

## 🎯 Purpose

This document defines the exact structure, behavior, and rules of the `pylearn_module`.

It is designed so that:

* Any AI agent can modify the system **without exploring the entire codebase**
* Changes remain **safe, consistent, and scalable**
* No regressions are introduced while extending lessons

---

# 📁 1. Exact File Structure

```
pylearn_module/
├── __init__.py
├── admin.py
├── apps.py
├── models.py
├── tests.py
├── urls.py
├── views.py
├── management/
├── migrations/
│
├── static/
│   ├── css/
│   │   ├── pylearn-core.css
│   │   └── pylearn-layout.css
│   │
│   └── js/
│       └── pylearn-lesson.js
│
└── templates/
    ├── base_pylearn.html
    ├── lesson_base_pylearn.html
    ├── lesson_intro_pylearn.html
    │
    ├── lessons/
    │   └── intro.html
    │
    └── pylearn/
        └── lessons/
            ├── default.html
            ├── intro.html
            ├── variables.html
            ├── datatypes.html
            ├── type-conversion.html
            └── operators.html
```

---

# 🧠 2. System Overview

## Lesson Loading Mechanism

Lessons are dynamically resolved using slug-based mapping:

```python
lesson_template = f"pylearn/lessons/{lesson.slug}.html"
```

### ⚠️ Critical Rule

Slug MUST match template filename exactly.

Example:

```
slug = "operators"
template = "pylearn/lessons/operators.html"
```

If mismatch occurs:
→ system falls back to `pylearn/lessons/default.html`

---

## Template Hierarchy

| Template                   | Role                                          |
| -------------------------- | --------------------------------------------- |
| `base_pylearn.html`        | Global layout (navbar, sidebar, theme)        |
| `lesson_base_pylearn.html` | Lesson wrapper (header, progress, completion) |
| `pylearn/lessons/*.html`   | Individual lesson content (partial templates) |

Lesson templates are **included**, not extended.

---

## Static Assets

| Type               | File                 |
| ------------------ | -------------------- |
| Core styles        | `pylearn-core.css`   |
| Layout styles      | `pylearn-layout.css` |
| Interaction engine | `pylearn-lesson.js`  |

---

# 🎨 3. Frontend System

## CSS Architecture

All styling uses `pylearn-*` namespace.

### Core (`pylearn-core.css`)

* Theme variables (dark/light)
* Typography
* Buttons, inputs, cards
* Code blocks

### Layout (`pylearn-layout.css`)

* Navbar
* Sidebar
* Grid system
* Responsive behavior

---

## ⚠️ Styling Rules

* NO inline styles
* ONLY use `pylearn-*` classes
* MUST support dark + light mode
* MUST be mobile responsive
* NO new CSS systems allowed

---

# ⚙️ 4. Interaction Engine

File:

```
static/js/pylearn-lesson.js
```

This is the **single source of truth for all interactivity**

---

## Responsibilities

### UI Behavior

* Sidebar toggle
* Theme switching (localStorage)
* Code copy

---

### Challenge System (`data-quiz`)

Handles:

* Input validation
* Feedback display
* Hint progression
* Completion tracking

---

### Validation Engine

#### Normalization

```js
value.replace(/\s+/g, "").toLowerCase()
```

---

#### Rule-based Validation (`data-rules`)

* Uses **token-based matching**
* Boundary-safe (prevents substring bugs)
* Order-independent

Example:

```
data-rules="is_logged_in,has_permission,notis_banned"
```

---

#### Pattern-based Validation (`data-patterns`)

* Exact expression matching
* Used for:

  * precedence
  * syntax-sensitive answers

---

## 🧠 Validation Engine Details

* Prevents permutation explosion
* Accepts logically equivalent answers
* Uses boundary-safe token matching
* Does NOT rely on strict string equality

---

## Hint System

* Progressive hints via:

  * `data-hints`
  * `.pylearn-quiz__hint`

---

## Event System

Event dispatched on success:

```
pylearn:lessonStepComplete
```

Used to:

* Track completion
* Enable mark-complete button
* Avoid inline scripts in templates

---

# 🎮 5. Challenge System

## Standard HTML Pattern

```html
<div class="pylearn-card" data-quiz
     data-rules="..."
     data-patterns="..."
     data-hints="...">

  <input class="pylearn-input" type="text">
  
  <button class="pylearn-btn" data-submit>
    Check
  </button>

  <div class="pylearn-quiz__feedback"></div>

</div>
```

---

## Behavior

* User submits answer
* Validation runs
* Feedback displayed
* On success:

  * `.is-correct` added
  * input + button disabled

---

# 🧭 6. Completion Flow

* Each solved challenge adds `.is-correct`
* JS tracks completed challenges
* When ALL challenges are complete:
  → enables `#mark-complete-btn`

Backend:

* `mark_complete_api` updates progress
* Sidebar unlocks next lesson

---

# 🔐 7. Safety Rules

STRICT — must never be violated:

* ❌ No `eval()`
* ❌ No backend execution of user code
* ❌ No inline `<script>` in templates
* ❌ No duplicate event listeners
* ❌ No DOM replacement hacks

---

# 🧩 8. Lesson Development Guide

## Step-by-step

1. Create Lesson in DB:

```python
Lesson.objects.create(...)
```

2. Create template:

```
templates/pylearn/lessons/<slug>.html
```

3. Add content sections:

* Explanation
* Examples
* Wrong cases
* Challenges

4. Add challenges using `data-quiz`

---

## Challenge Requirements

Each lesson must include:

```
Explain → Show → Break → Fix → Practice → Challenge
```

---

# ⚠️ 9. Critical Constraints

Agents MUST NOT:

* Rewrite full templates
* Break slug-template mapping
* Introduce new CSS systems
* Duplicate JS logic
* Hardcode values like “3 challenges”
* Add inline styles or scripts

---

# 🧠 10. Single Source of Truth

* ALL logic → `pylearn-lesson.js`
* Templates → structure only
* CSS → design only

---

# 🚀 11. Scalability Design

System supports:

* Unlimited lessons
* Variable number of challenges per lesson
* Multiple correct answers
* Progressive hint systems

---

# 🔮 12. Future Extensions

Planned (do NOT implement inside lessons):

* Python execution sandbox
* Advanced analytics
* Adaptive difficulty

---

# ✅ Summary

This system is:

* Modular
* Safe
* Scalable
* Interactive

All future changes must respect this architecture.
