# Requirements Document

## Introduction

This feature adds a beautiful, minimal notification selection and deletion UX to the existing Django CRM application. The notification dropdown in the top navbar already supports real-time polling, mark-all-read, and per-notification click-to-open. This feature extends it with:

1. A polished visual improvement to the existing "Mark all read" button (Phase 2).
2. A lightweight, non-destructive selection mode that lets users multi-select and delete notifications (Phases 3–5).

The design must preserve the existing "cute", lightweight, modern notification card aesthetic, remain fully responsive on mobile, and be safe against accidental deletion of any non-notification data (tasks, leaves, tickets, etc.).

---

## Glossary

- **Notification_Dropdown**: The `<ul id="notificationList">` Bootstrap dropdown rendered in the top navbar.
- **Notification_Card**: A single `<div class="notification-item">` rendered inside the dropdown for one `UserNotification` record.
- **Normal_Mode**: The default state of the Notification_Dropdown — cards are read-only, no checkboxes visible.
- **Selection_Mode**: The activated state where Notification_Cards show soft check indicators and a floating action bar appears.
- **Action_Bar**: The minimal floating control strip shown during Selection_Mode containing "Delete Selected", "Select All", and "Cancel" controls.
- **Mark_All_Read_Button**: The existing `<button id="markAllReadBtn">` rendered in the dropdown header.
- **Delete_Endpoint**: The new Django view that accepts a list of notification IDs and deletes only `UserNotification` rows owned by `request.user`.
- **Notification_JS**: The inline `<script>` block in `sidebar.html` that handles polling, rendering, and event delegation for the Notification_Dropdown.
- **Unread_Badge**: The `<span id="notifBadge">` element showing the count of unread notifications on the bell icon.
- **UserNotification**: The Django model (`notifications.UserNotification`) with fields: `id`, `message`, `is_read`, `created_at`, `category`, `user` (FK).

---

## Requirements

### Requirement 1: Mark-All-Read Button Visual Polish

**User Story:** As a CRM user, I want the "Mark all read" button to look visually consistent with the notification dropdown's modern design, so that the header area feels polished and touch-friendly.

#### Acceptance Criteria

1. THE Mark_All_Read_Button SHALL have padding of at least 4px vertical and 8px horizontal so that the touch target meets a minimum of 32×32 px on mobile.
2. THE Mark_All_Read_Button SHALL display an icon (e.g., `bi-check2-all`) aligned to the left of the label text with a 4px gap.
3. WHEN the user hovers over the Mark_All_Read_Button on a pointer device, THE Mark_All_Read_Button SHALL transition its text colour to the brand accent (`#3ecfff`) within 200ms.
4. THE Mark_All_Read_Button SHALL use `font-size: 12px` and `font-weight: 500` to remain visually subordinate to the "Notifications" heading.
5. THE Mark_All_Read_Button SHALL preserve its existing POST-to-`mark_all_notifications_read` functionality without modification.

---

### Requirement 2: Select Mode Trigger

**User Story:** As a CRM user, I want a subtle "Select" trigger in the notification header, so that I can enter selection mode without cluttering the normal notification view.

#### Acceptance Criteria

1. THE Notification_Dropdown header SHALL render a "Select" trigger button alongside the Mark_All_Read_Button in Normal_Mode.
2. THE Select trigger button SHALL use `font-size: 12px`, a muted colour (`text-muted`), and no border or background in Normal_Mode so that it does not compete visually with notification content.
3. WHEN the user taps or clicks the Select trigger, THE Notification_Dropdown SHALL transition to Selection_Mode.
4. WHEN the Notification_Dropdown transitions to Selection_Mode, THE Select trigger SHALL be hidden and replaced by the Action_Bar.
5. THE Select trigger SHALL have a minimum touch target of 32×32 px on mobile viewports (≤ 768px).

---

### Requirement 3: Selection Mode — Card Check Indicators

**User Story:** As a CRM user, I want to see soft check indicators on notification cards during selection mode, so that I can clearly identify which notifications I have selected.

#### Acceptance Criteria

1. WHEN Selection_Mode is active, THE Notification_Card SHALL display a circular check indicator (24×24 px) in the top-right corner of each card.
2. WHEN a Notification_Card is in the unselected state during Selection_Mode, THE check indicator SHALL render as an empty circle with a 1.5px muted border and no fill.
3. WHEN the user taps or clicks a Notification_Card during Selection_Mode, THE Notification_Card SHALL toggle to the selected state.
4. WHEN a Notification_Card is in the selected state, THE check indicator SHALL render with a filled accent background (`#3ecfff`) and a white checkmark icon.
5. WHEN a Notification_Card is in the selected state, THE Notification_Card SHALL apply a subtle highlight background (`rgba(62, 207, 255, 0.08)`) to distinguish it from unselected cards.
6. WHEN Selection_Mode is active, THE Notification_Card click handler SHALL NOT navigate to the notification URL (normal click-to-open behaviour is suspended).
7. THE check indicator transition between unselected and selected states SHALL complete within 150ms using a CSS transition.

---

### Requirement 4: Selection Mode — Action Bar

**User Story:** As a CRM user, I want a minimal floating action bar during selection mode, so that I can delete selected notifications, select all, or cancel without cluttering the dropdown.

#### Acceptance Criteria

1. WHEN Selection_Mode is active, THE Action_Bar SHALL be rendered as a sticky element at the bottom of the Notification_Dropdown, visible without scrolling.
2. THE Action_Bar SHALL contain exactly three controls: "Delete Selected", "Select All", and "Cancel".
3. THE Action_Bar SHALL use a compact height (≤ 44px) and full-width layout so that it does not obscure notification cards unnecessarily.
4. WHEN no Notification_Cards are selected, THE "Delete Selected" control SHALL be visually disabled (reduced opacity, `pointer-events: none`).
5. WHEN at least one Notification_Card is selected, THE "Delete Selected" control SHALL be visually enabled and show the count of selected notifications in its label (e.g., "Delete (3)").
6. WHEN the user activates "Select All", THE Notification_JS SHALL mark all currently rendered Notification_Cards as selected.
7. WHEN all Notification_Cards are already selected and the user activates "Select All", THE Notification_JS SHALL deselect all Notification_Cards (toggle behaviour).
8. WHEN the user activates "Cancel", THE Notification_Dropdown SHALL return to Normal_Mode with all selections cleared.
9. THE Action_Bar SHALL animate into view with a slide-up transition of 200ms when Selection_Mode is entered.

---

### Requirement 5: Deletion — Backend Safety

**User Story:** As a system administrator, I want the deletion endpoint to only delete notification rows owned by the requesting user, so that no task, leave, ticket, project, or approval data is ever affected.

#### Acceptance Criteria

1. THE Delete_Endpoint SHALL accept only HTTP POST requests; WHEN any other method is used, THE Delete_Endpoint SHALL return HTTP 405.
2. THE Delete_Endpoint SHALL require an authenticated session; IF the request is unauthenticated, THEN THE Delete_Endpoint SHALL return HTTP 302 to the login page.
3. WHEN a POST request is received, THE Delete_Endpoint SHALL parse a JSON body containing an `ids` array of integer notification IDs.
4. THE Delete_Endpoint SHALL execute a single queryset deletion scoped exclusively to `UserNotification.objects.filter(id__in=ids, user=request.user)`.
5. THE Delete_Endpoint SHALL NOT issue any query against `Task`, `TraineeTask`, `TelecallerTask`, `Leave`, `Ticket`, or any other non-notification model.
6. WHEN the deletion completes, THE Delete_Endpoint SHALL return a JSON response `{"status": "ok", "deleted": <count>, "unread_count": <remaining_unread>}` with HTTP 200.
7. IF the `ids` array is empty or missing, THEN THE Delete_Endpoint SHALL return `{"status": "error", "error": "No IDs provided"}` with HTTP 400.
8. IF any ID in the `ids` array does not belong to `request.user`, THEN THE Delete_Endpoint SHALL silently ignore that ID (ownership filter handles this automatically).

---

### Requirement 6: Deletion — Frontend Flow

**User Story:** As a CRM user, I want the deletion to feel instant and safe, so that selected notifications disappear cleanly and the unread count updates correctly.

#### Acceptance Criteria

1. WHEN the user activates "Delete Selected", THE Notification_JS SHALL POST the selected IDs to the Delete_Endpoint with the CSRF token in the `X-CSRFToken` header.
2. WHILE the deletion request is in-flight, THE "Delete Selected" control SHALL be disabled to prevent duplicate submissions.
3. WHEN the Delete_Endpoint returns `{"status": "ok"}`, THE Notification_JS SHALL remove the corresponding Notification_Cards from the DOM without a full re-render.
4. WHEN the Delete_Endpoint returns `{"status": "ok"}`, THE Notification_JS SHALL update the Unread_Badge count using the `unread_count` value from the response.
5. WHEN the Delete_Endpoint returns `{"status": "ok"}`, THE Notification_Dropdown SHALL return to Normal_Mode automatically.
6. IF the Delete_Endpoint returns a non-200 response, THEN THE Notification_JS SHALL log the error to the console and return to Normal_Mode without removing any cards.
7. WHEN all notifications are deleted, THE Notification_JS SHALL render the "No notifications" empty state in the Notification_Dropdown.

---

### Requirement 7: Realtime Refresh Compatibility

**User Story:** As a CRM user, I want the selection state to be handled gracefully during the 60-second polling refresh, so that I never lose my selection unexpectedly or see stale data.

#### Acceptance Criteria

1. WHILE Selection_Mode is active, THE Notification_JS polling interval SHALL be suspended (no re-render triggered by `setInterval`).
2. WHILE Selection_Mode is active, THE `visibilitychange` handler SHALL NOT trigger a re-render.
3. WHEN the user exits Selection_Mode (via Cancel or after successful deletion), THE Notification_JS SHALL immediately trigger one `fetchNotifications()` call to resync state.
4. WHEN `fetchNotifications()` runs and the new hash differs from `lastNotifHash`, THE Notification_JS SHALL only re-render if Selection_Mode is NOT active.
5. WHEN a new notification arrives during Selection_Mode (detected on exit), THE Unread_Badge SHALL update correctly after the resync fetch.

---

### Requirement 8: Responsiveness and Mobile UX

**User Story:** As a CRM user on a mobile device, I want the selection and deletion UX to work comfortably on small screens, so that I can manage notifications without layout breakage.

#### Acceptance Criteria

1. THE Notification_Dropdown width SHALL remain 300px on all viewports; the Action_Bar SHALL fit within this width without horizontal overflow.
2. THE Action_Bar controls SHALL have a minimum touch target height of 36px on viewports ≤ 768px.
3. WHEN the Notification_Dropdown is open on a viewport ≤ 768px, THE Action_Bar SHALL remain visible at the bottom of the dropdown without requiring the user to scroll past notification cards.
4. THE check indicator on each Notification_Card SHALL be positioned so that it does not overlap the notification message text on any viewport width.
5. THE Action_Bar label text SHALL truncate gracefully (e.g., "Delete (3)" not "Delete Selected (3)") on narrow viewports to prevent button wrapping.
6. THE Selection_Mode entry and exit animations SHALL respect the `prefers-reduced-motion` media query by disabling transitions when the user has requested reduced motion.
