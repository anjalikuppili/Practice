# Design Document — notification-select-delete

## Overview

This feature adds multi-select and bulk-delete capability to the existing notification dropdown in the CRM's top navbar. It is implemented as a minimal, surgical extension of the existing notification system — no new pages, no new models, no migrations.

The change set is:

1. **One new Django view** (`delete_notifications`) and one new URL pattern.
2. **Modifications to `fetchNotifications()`** in `sidebar.html` — a guard flag and two additions to the header/card template strings.
3. **New JS functions** (`enterSelectionMode`, `exitSelectionMode`, `updateActionBar`, `handleDeleteSelected`, `handleSelectAll`) added to the same inline `<script>` block.
4. **CSS additions** appended to `sidebar.css`.

All existing notification behaviour (polling, hash-guard, mark-all-read, click-to-open, badge updates, recovery notifications) is preserved exactly.

---

## Architecture

The feature introduces a two-state client-side state machine layered on top of the existing polling architecture.

```
┌─────────────────────────────────────────────────────────────────┐
│                        NORMAL MODE                              │
│  • Polling active (setInterval 60s)                             │
│  • visibilitychange → fetchNotifications()                      │
│  • Hash guard → skip rerender if unchanged                      │
│  • Card click → navigate to /notifications/open/<id>/           │
│  • Header: "Notifications" | [Mark all read] [Select]           │
└──────────────────────┬──────────────────────────────────────────┘
                       │ click #notifSelectBtn
                       ▼
┌─────────────────────────────────────────────────────────────────┐
│                      SELECTION MODE                             │
│  • fetchNotifications() runs (fetch + hash update)              │
│    but DOM rerender is BLOCKED by isSelectionMode flag          │
│  • Card click → toggle .selected + selectedIds Set              │
│  • Action bar visible at bottom (sticky)                        │
│  • Delete button label: "Delete (N)" when N > 0                 │
└──────────────────────┬──────────────────────────────────────────┘
                       │ Cancel / successful delete
                       ▼
              exitSelectionMode()
              lastNotifHash = ""
              fetchNotifications()  ← forced resync
```

### State Transition Summary

| Trigger | From | To | Side Effects |
|---|---|---|---|
| Click `#notifSelectBtn` | NORMAL | SELECTION | Add `.selection-mode` to `#notificationList`, inject action bar |
| Click `#notifCancelBtn` | SELECTION | NORMAL | Clear `selectedIds`, remove `.selection-mode`, resync fetch |
| Successful DELETE response | SELECTION | NORMAL | Remove deleted cards, update badge, resync fetch |
| Error DELETE response | SELECTION | NORMAL | No DOM removal, resync fetch |

---

## Components and Interfaces

### Backend: `delete_notifications` view

**Location:** `notifications/views.py`

**Signature:**
```python
@login_required
def delete_notifications(request):
    ...
```

**Contract:**

| Condition | Response |
|---|---|
| Method ≠ POST | `{"status": "error", "error": "POST required"}` HTTP 405 |
| Unauthenticated | HTTP 302 → login page (handled by `@login_required`) |
| `ids` missing or empty list | `{"status": "error", "error": "No IDs provided"}` HTTP 400 |
| Valid request | `{"status": "ok", "deleted": N, "unread_count": M}` HTTP 200 |

**URL:** `notifications/delete/` → `name="delete_notifications"`

**No `@csrf_exempt`** — the frontend sends `X-CSRFToken` header, so standard Django CSRF protection applies.

---

### Frontend: State Variables

All new state lives at module level in the existing inline `<script>` block, alongside `lastNotifHash`:

```javascript
let isSelectionMode = false;
const selectedIds = new Set();   // Set<number>
```

---

### Frontend: Modified `fetchNotifications()`

The existing function is modified in two places only:

1. **Header template string** — adds `#notifSelectBtn` alongside `#markAllReadBtn`.
2. **Card template string** — adds `<span class="notif-check-indicator"></span>` inside the card flex layout.
3. **Selection mode guard** — inserted after the hash check, before `list.innerHTML = ...`.

```
fetch → parse → recovery notification → hash check
  → [NEW] if (isSelectionMode) return;   ← guard
  → list.innerHTML = header (with selectBtn)
  → render cards (with check indicator span)
  → update badge
```

---

### Frontend: New Functions

**`enterSelectionMode()`**
- Sets `isSelectionMode = true`
- Adds `.selection-mode` class to `#notificationList`
- Injects `#notifActionBar` `<li>` into `#notificationList`
- Attaches click handlers to action bar buttons
- Calls `requestAnimationFrame(() => actionBar.classList.add('visible'))` for slide-up animation

**`exitSelectionMode()`**
- Sets `isSelectionMode = false`
- Clears `selectedIds`
- Removes `.selection-mode` from `#notificationList`
- Removes `#notifActionBar` from DOM
- Resets `lastNotifHash = ""`
- Calls `fetchNotifications()` for immediate resync

**`updateActionBar()`**
- Called after every `selectedIds` mutation
- Updates `#notifDeleteBtn` label: `"Delete (N)"` when N > 0, `"Delete"` when 0
- Toggles `opacity` and `pointer-events` on `#notifDeleteBtn`

**`handleSelectAll()`**
- If all cards are selected → deselect all (clear `selectedIds`, remove `.selected` from all cards)
- Otherwise → select all (add all card IDs to `selectedIds`, add `.selected` to all cards)
- Calls `updateActionBar()`

**`handleDeleteSelected()`**
- Disables `#notifDeleteBtn`
- POSTs `{ids: [...selectedIds]}` to `deleteNotifUrl` with `X-CSRFToken` header
- On success: removes deleted cards from DOM, updates badge, calls `exitSelectionMode()`
- On error: logs to console, calls `exitSelectionMode()`

---

### Frontend: Event Delegation Extension

The existing `notificationList.addEventListener("click", ...)` handler is extended with two new branches:

```javascript
// NEW: Select button
if (e.target.closest("#notifSelectBtn")) {
    e.preventDefault();
    enterSelectionMode();
    return;
}

// MODIFIED: Card click — check mode before navigating
const notifDiv = e.target.closest(".notification-item");
if (!notifDiv) return;

if (isSelectionMode) {
    // Toggle selection
    const id = parseInt(notifDiv.dataset.id, 10);
    if (selectedIds.has(id)) {
        selectedIds.delete(id);
        notifDiv.classList.remove("selected");
    } else {
        selectedIds.add(id);
        notifDiv.classList.add("selected");
    }
    updateActionBar();
    return;
}

// Normal mode: navigate
window.location.href = `/notifications/open/${notifDiv.dataset.id}/`;
```

---

## Data Models

No model changes. The feature operates entirely on the existing `UserNotification` model.

The delete endpoint uses a single queryset:

```python
deleted_count, _ = UserNotification.objects.filter(
    id__in=ids,
    user=request.user,
).delete()
```

The `user=request.user` filter is the sole ownership guarantee. No explicit per-ID validation is needed — IDs not belonging to `request.user` are silently excluded by the queryset.

After deletion, `unread_count` is computed as:

```python
unread_count = UserNotification.objects.filter(
    user=request.user,
    is_read=False,
).count()
```

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property Reflection

Before writing properties, redundancies in the prework are resolved:

- **7.1, 7.2, 7.4** all test the same `isSelectionMode` guard in `fetchNotifications()`. They are consolidated into one property.
- **5.4 and 5.8** both test ownership scoping of the delete queryset. They are consolidated into one property.
- **4.4 and 4.5** both test the delete button's enabled/disabled state as a function of `selectedIds.size`. They are consolidated into one property covering the full range (0 → disabled, N > 0 → enabled with count label).
- **3.3 and 3.6** are distinct: 3.3 tests toggle behavior, 3.6 tests navigation suppression. Both are kept.

---

### Property 1: Selection mode blocks DOM rerender

*For any* call to `fetchNotifications()` while `isSelectionMode` is `true`, the `#notificationList` DOM must not be modified — regardless of whether the fetched data hash differs from `lastNotifHash`.

**Validates: Requirements 7.1, 7.2, 7.4**

---

### Property 2: Card click toggles selection state

*For any* notification card rendered in selection mode, clicking it once must add its ID to `selectedIds` and add the `.selected` class; clicking it again must remove its ID from `selectedIds` and remove the `.selected` class. The toggle must be consistent across any card ID and any initial selection state.

**Validates: Requirements 3.3**

---

### Property 3: Navigation suppressed in selection mode

*For any* notification card click that occurs while `isSelectionMode` is `true`, `window.location.href` must not change.

**Validates: Requirements 3.6**

---

### Property 4: Delete button state reflects selection count

*For any* value of `selectedIds.size`, the `#notifDeleteBtn` must be visually disabled (opacity 0.4, pointer-events none) when the size is 0, and visually enabled with label `"Delete (N)"` when the size is N > 0.

**Validates: Requirements 4.4, 4.5**

---

### Property 5: Select All is a round-trip toggle

*For any* list of notification cards where all cards are already selected, invoking `handleSelectAll()` must result in zero selected cards (`selectedIds.size === 0` and no card has the `.selected` class).

**Validates: Requirements 4.7**

---

### Property 6: Delete endpoint ownership isolation

*For any* POST to `delete_notifications` containing a mix of IDs owned by `request.user` and IDs owned by other users, only the IDs belonging to `request.user` must be deleted. The `UserNotification` rows of all other users must remain unchanged.

**Validates: Requirements 5.4, 5.8**

---

### Property 7: Delete response counts are accurate

*For any* valid POST to `delete_notifications` with a set of IDs owned by `request.user`, the response `deleted` field must equal the number of `UserNotification` rows that existed and belonged to `request.user` before the request, and `unread_count` must equal the number of `UserNotification` rows with `is_read=False` belonging to `request.user` after the deletion.

**Validates: Requirements 5.6**

---

### Property 8: Deleted cards are removed from DOM

*For any* successful delete response containing a set of IDs, every `.notification-item[data-id=X]` where X is in the deleted set must be absent from `#notificationList` after the response is processed.

**Validates: Requirements 6.3**

---

### Property 9: Badge reflects unread count from response

*For any* delete response with any `unread_count` value, the `#notifBadge` text content must equal that value (displayed when > 0, hidden when 0).

**Validates: Requirements 6.4**

---

## Error Handling

### Backend

| Error Condition | Handling |
|---|---|
| Non-POST method | Return HTTP 405 with `{"status": "error", "error": "POST required"}` |
| Unauthenticated request | `@login_required` redirects to login (HTTP 302) |
| Malformed JSON body | Catch `json.JSONDecodeError`, return HTTP 400 with `{"status": "error", "error": "Invalid JSON"}` |
| Empty or missing `ids` | Return HTTP 400 with `{"status": "error", "error": "No IDs provided"}` |
| IDs not belonging to user | Silently ignored by `user=request.user` filter — not an error |
| Database error | Let Django's default 500 handler respond; no special handling needed |

### Frontend

| Error Condition | Handling |
|---|---|
| Non-200 response from delete endpoint | `console.error(...)`, call `exitSelectionMode()`, no DOM removal |
| Network failure (fetch throws) | `console.error(...)`, call `exitSelectionMode()`, no DOM removal |
| `fetchNotifications()` fails during resync | Existing `catch (err)` handler logs and continues — no change needed |
| Delete button clicked with empty selection | Prevented by `pointer-events: none` on the button |

---

## Testing Strategy

### Unit / Example-Based Tests (Django — `pytest` + `pytest-django`)

These cover specific scenarios and error conditions for the backend view.

**`test_delete_notifications_method_not_allowed`**
- Send GET, PUT, PATCH to `notifications/delete/`
- Assert HTTP 405

**`test_delete_notifications_requires_auth`**
- Send unauthenticated POST
- Assert HTTP 302

**`test_delete_notifications_empty_ids`**
- Send `{"ids": []}` and `{}` (missing key)
- Assert HTTP 400, `{"status": "error", "error": "No IDs provided"}`

**`test_delete_notifications_invalid_json`**
- Send malformed body
- Assert HTTP 400

**`test_delete_notifications_success_example`**
- Create 3 notifications for user (2 unread, 1 read)
- Delete 2 of them
- Assert HTTP 200, `deleted=2`, `unread_count` is correct, rows are gone from DB

**`test_delete_notifications_empty_state`**
- Delete all notifications for user
- Assert `deleted` equals total count, DB has zero rows for user

### Property-Based Tests (Django — `pytest` + `hypothesis`)

Each property test runs a minimum of 100 iterations.

**Property 6: Ownership isolation**
```
# Feature: notification-select-delete, Property 6: Delete endpoint ownership isolation
@given(
    own_ids=st.lists(st.integers(min_value=1), min_size=1, max_size=10),
    other_ids=st.lists(st.integers(min_value=1), min_size=0, max_size=10),
)
def test_delete_only_affects_owner(own_ids, other_ids, ...):
    # Create notifications for request.user and another user
    # POST ids = own_ids + other_ids
    # Assert: all own notifications with matching IDs are deleted
    # Assert: all other user's notifications are untouched
```

**Property 7: Response counts are accurate**
```
# Feature: notification-select-delete, Property 7: Delete response counts are accurate
@given(
    notifications=st.lists(st.fixed_dictionaries({
        "is_read": st.booleans()
    }), min_size=1, max_size=20),
    ids_to_delete=st.integers(min_value=0),  # index into list
)
def test_delete_response_counts(notifications, ...):
    # Create N notifications with varying is_read
    # Delete a subset
    # Assert response.deleted == len(subset that existed)
    # Assert response.unread_count == remaining unread
```

### Frontend Tests (JavaScript — `vitest` + `jsdom`)

**Example-based:**
- `fetchNotifications()` header HTML contains `#notifSelectBtn`
- Card HTML contains `.notif-check-indicator`
- Clicking `#notifSelectBtn` sets `isSelectionMode = true` and adds `.selection-mode`
- Clicking `#notifCancelBtn` clears `selectedIds` and removes `.selection-mode`
- Clicking `#notifSelectAllBtn` selects all cards
- After successful delete response, `isSelectionMode` is false
- After error delete response, no cards are removed from DOM
- `exitSelectionMode()` calls `fetchNotifications()` once

**Property-based (fast-check):**

```javascript
// Feature: notification-select-delete, Property 1: Selection mode blocks DOM rerender
fc.assert(fc.asyncProperty(
    fc.array(fc.record({ id: fc.integer(), message: fc.string(), is_read: fc.boolean() })),
    async (notifications) => {
        // Set isSelectionMode = true, mock fetch to return notifications
        // Call fetchNotifications()
        // Assert list.innerHTML was not modified
    }
), { numRuns: 100 });

// Feature: notification-select-delete, Property 2: Card click toggles selection state
fc.assert(fc.property(
    fc.integer({ min: 1, max: 9999 }),
    fc.boolean(),  // initial selected state
    (id, initiallySelected) => {
        // Set up card with data-id=id, optionally pre-selected
        // Click card in selection mode
        // Assert selectedIds and .selected class toggled correctly
    }
), { numRuns: 100 });

// Feature: notification-select-delete, Property 3: Navigation suppressed in selection mode
fc.assert(fc.property(
    fc.integer({ min: 1, max: 9999 }),
    (id) => {
        // Set isSelectionMode = true
        // Click card with data-id=id
        // Assert window.location.href unchanged
    }
), { numRuns: 100 });

// Feature: notification-select-delete, Property 4: Delete button state reflects selection count
fc.assert(fc.property(
    fc.array(fc.integer({ min: 1, max: 9999 }), { minLength: 0, maxLength: 20 }),
    (ids) => {
        // Set selectedIds to new Set(ids)
        // Call updateActionBar()
        // If ids.length === 0: assert button disabled
        // If ids.length > 0: assert button enabled, label = "Delete (N)"
    }
), { numRuns: 100 });

// Feature: notification-select-delete, Property 5: Select All is a round-trip toggle
fc.assert(fc.property(
    fc.array(fc.integer({ min: 1, max: 9999 }), { minLength: 1, maxLength: 20 }),
    (ids) => {
        // Render cards for all ids, select all of them
        // Call handleSelectAll()
        // Assert selectedIds.size === 0 and no card has .selected
    }
), { numRuns: 100 });

// Feature: notification-select-delete, Property 8: Deleted cards removed from DOM
fc.assert(fc.asyncProperty(
    fc.array(fc.integer({ min: 1, max: 9999 }), { minLength: 1, maxLength: 10 }),
    async (ids) => {
        // Render cards for ids, select them, mock successful delete response
        // Call handleDeleteSelected()
        // Assert no .notification-item[data-id=X] exists for any X in ids
    }
), { numRuns: 100 });

// Feature: notification-select-delete, Property 9: Badge reflects unread count from response
fc.assert(fc.asyncProperty(
    fc.integer({ min: 0, max: 999 }),
    async (unreadCount) => {
        // Mock delete response with unread_count = unreadCount
        // Call handleDeleteSelected()
        // Assert #notifBadge text = unreadCount (visible if > 0, hidden if 0)
    }
), { numRuns: 100 });
```

### CSS Smoke Checks

Verified by reading `sidebar.css` after the append:

- `#markAllReadBtn` has `font-size: 12px`, `font-weight: 500`, `min-height: 32px`, `transition: color 0.2s ease`
- `#markAllReadBtn:hover` has `color: #3ecfff`
- `#notifSelectBtn` has `font-size: 12px`, `min-height: 32px`, `border: none`, `background: none`
- `.notif-check-indicator` has `display: none`, `width: 24px`, `height: 24px`, `border-radius: 50%`, `transition: all 0.15s ease`
- `#notificationList.selection-mode .notif-check-indicator` has `display: flex`
- `.notification-item.selected .notif-check-indicator` has `background: #3ecfff`
- `#notifActionBar` has `position: sticky`, `bottom: 0`, `height: 44px`, `transform: translateY(100%)`, `transition: transform 0.2s ease`
- `#notifActionBar.visible` has `transform: translateY(0)`
- `@media (prefers-reduced-motion: reduce)` disables transitions for action bar and check indicator
- `@media (max-width: 768px)` sets `min-height: 36px` for action bar buttons

---

## Files to Modify

| File | Change Type | Description |
|---|---|---|
| `notifications/views.py` | Addition | Add `delete_notifications` view function |
| `notifications/urls.py` | Addition | Add `path("delete/", views.delete_notifications, name="delete_notifications")` |
| `dashboard_base/templates/sidebar.html` | Modification | Add `deleteNotifUrl` template variable, extend `fetchNotifications()` with guard + updated templates, add new JS functions, extend event delegation handler |
| `dashboard_base/static/css/sidebar.css` | Append | Add CSS rules for `#markAllReadBtn`, `#notifSelectBtn`, `.notif-check-indicator`, `#notifActionBar`, and responsive/reduced-motion overrides |

No migrations needed. No new files needed.
