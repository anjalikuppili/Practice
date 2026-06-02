/**
 * pylearn-lesson.js
 * Handles sidebar, theme, code copy, quiz interaction, and async completion.
 */

"use strict";

function pylLearnSidebar() {
  const sidebar = document.getElementById("pylearn-sidebar");
  const toggle = document.querySelector(".pylearn-sidebar-toggle");
  if (!sidebar || !toggle) return;
  if (sidebar._pylearnSidebarInitialized) return;
  sidebar._pylearnSidebarInitialized = true;

  const isMobile = () => window.innerWidth <= 768;

  toggle.addEventListener("click", () => {
    if (isMobile()) {
      sidebar.classList.toggle("is-open");
      toggle.setAttribute(
        "aria-expanded",
        sidebar.classList.contains("is-open") ? "true" : "false"
      );
    } else {
      sidebar.classList.toggle("is-collapsed");
      toggle.setAttribute(
        "aria-expanded",
        sidebar.classList.contains("is-collapsed") ? "false" : "true"
      );
    }
  });

  document.addEventListener("click", (e) => {
    if (
      isMobile() &&
      sidebar.classList.contains("is-open") &&
      !sidebar.contains(e.target) &&
      !toggle.contains(e.target)
    ) {
      sidebar.classList.remove("is-open");
      toggle.setAttribute("aria-expanded", "false");
    }
  });

  const activeLink = sidebar.querySelector(
    ".pylearn-lesson-list__item--current .pylearn-lesson-list__link"
  );
  if (activeLink) {
    activeLink.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }
}

function pylLearnTheme() {
  const btn = document.querySelector(".pylearn-theme-toggle");
  const root = document.documentElement;
  const storageKey = "pylearn-theme";

  const saved = localStorage.getItem(storageKey) || "dark";
  root.setAttribute("data-pylearn-theme", saved);

  if (!btn) return;
  if (btn._pylearnThemeInitialized) return;
  btn._pylearnThemeInitialized = true;

  btn.addEventListener("click", () => {
    const next = root.getAttribute("data-pylearn-theme") === "dark" ? "light" : "dark";
    root.setAttribute("data-pylearn-theme", next);
    try {
      localStorage.setItem(storageKey, next);
    } catch (_) {
      /* Storage can be disabled. */
    }
  });
}

function pylLearnCopy() {
  document.querySelectorAll(".pylearn-code-block__copy").forEach((btn) => {
    if (btn._pylearnCopyInitialized) return;
    btn._pylearnCopyInitialized = true;
    btn.addEventListener("click", () => {
      const pre = btn.closest(".pylearn-code-block")?.querySelector("code");
      const text = pre?.innerText ?? "";
      if (!text) return;

      navigator.clipboard.writeText(text).then(() => {
        btn.textContent = "Copied!";
        btn.classList.add("copied");
        setTimeout(() => {
          btn.textContent = "Copy";
          btn.classList.remove("copied");
        }, 2000);
      }).catch(() => {
        /* Clipboard unavailable. */
      });
    });
  });
}

function pylLearnQuiz() {
  const normalizeAnswer = (value) => value.toString().trim().replace(/\s+/g, " ").toLowerCase();
  const normalize = (value) => value.toString().replace(/\s+/g, "").toLowerCase();
  const collapseWhitespace = (value) => value.toString().replace(/\s+/g, "").toLowerCase();
  const parsePatterns = (raw) => {
    if (!raw) return [];
    return raw
      .toString()
      .split(/\s*[,|]\s*/)
      .map((pattern) => pattern.trim())
      .filter(Boolean);
  };

  const parseRules = (raw) => {
    if (!raw) return [];
    return raw
      .toString()
      .split(/\s*[,|;]\s*/)
      .map((rule) => rule.trim().replace(/\s+/g, ""))
      .filter(Boolean)
      .map((rule) => rule.toLowerCase());
  };

function containsToken(input, token) {
  // Since input is fully normalized (no spaces),
  // just check direct presence
  return input.indexOf(token) !== -1;
}

const validateLogicalExpression = (input, rules) => {
  const normalized = normalize(input);

  const missing = [];

  for (const rule of rules) {
    if (!normalized.includes(rule)) {
      missing.push(rule);
    }
  }

  return {
    isValid: missing.length === 0,
    missing
  };
};

  const getHints = (quiz) => {
    const explicitHints = Array.from(quiz.querySelectorAll(".pylearn-quiz__hint")).map((hintEl) =>
      hintEl.textContent.trim()
    );

    if (explicitHints.length) {
      explicitHints.forEach((hintEl) => {
        hintEl.hidden = true;
      });
      return explicitHints;
    }

    if (quiz.dataset.hints) {
      return parsePatterns(quiz.dataset.hints);
    }

    return [];
  };

  const renderFeedback = (feedback, message, status) => {
    if (!feedback) return;
    feedback.hidden = false;
    feedback.textContent = message;
    feedback.className = `pylearn-quiz__feedback ${status}`;
  };

  const getHintMessage = (hints, attempt) => {
    if (!hints.length) return "";
    const index = Math.min(attempt - 1, hints.length - 1);
    return hints[index] ? ` Hint ${index + 1}: ${hints[index]}` : "";
  };

  const isCorrectOption = (option) => {
    const raw = option.dataset.answer || "";
    const patterns = parsePatterns(raw).map((pattern) => pattern.toLowerCase());
    const label = collapseWhitespace(option.textContent);

    if (patterns.some((pattern) => pattern === "correct")) {
      return true;
    }

    if (patterns.some((pattern) => ["wrong", "incorrect", "false", "no"].includes(pattern))) {
      return false;
    }

    return patterns.some((pattern) => collapseWhitespace(pattern) === label);
  };

  const markCorrectSelection = (options) => {
    options.forEach((option) => {
      option.disabled = true;
      if (isCorrectOption(option)) {
        option.classList.add("is-correct");
      }
    });
  };

  const initializeAttemptCount = (quiz) => {
    if (!quiz.dataset.attempts) {
      quiz.dataset.attempts = "0";
    }
    return Number(quiz.dataset.attempts);
  };

  document.querySelectorAll("[data-quiz]").forEach((quiz) => {
    if (quiz._pylearnQuizInitialized) return;
    quiz._pylearnQuizInitialized = true;

    const options = Array.from(quiz.querySelectorAll(".pylearn-quiz__option"));
    const feedback = quiz.querySelector(".pylearn-quiz__feedback");
    const hints = getHints(quiz);
    const textInput = quiz.querySelector("input[type=text], textarea");
    const submitButton = quiz.querySelector("button[type=submit], button[data-submit]");

    initializeAttemptCount(quiz);

    const handleAnswer = (selectedAnswer, wrongReason) => {
      const attempt = Number(quiz.dataset.attempts || 0) + 1;
      quiz.dataset.attempts = String(attempt);

      if (selectedAnswer.field) {
        selectedAnswer.field.classList.remove("is-wrong", "is-correct");
      }

      if (selectedAnswer.isCorrect) {
        markCorrectSelection(options);
        quiz.classList.add("is-correct");
        
        // Centralized lesson completion tracking
        const lessonQuizzes = document.querySelectorAll('[data-quiz].is-correct');
        const markCompleteBtn = document.getElementById('mark-complete-btn');
        if (markCompleteBtn && lessonQuizzes.length >= 3) {
          markCompleteBtn.disabled = false;
          markCompleteBtn.classList.remove('pylearn-btn--disabled');
        }
        
        document.dispatchEvent(new Event("pylearn:lessonStepComplete"));

        if (selectedAnswer.field) {
          selectedAnswer.field.classList.add("is-correct");
          selectedAnswer.field.disabled = true;
        }
        if (selectedAnswer.button) {
          selectedAnswer.button.disabled = true;
        }
        renderFeedback(feedback, "Correct! Nice work.", "is-correct");
        return;
      }

      if (selectedAnswer.option) {
        selectedAnswer.option.classList.add("is-wrong");
        selectedAnswer.option.disabled = true;
      }

      if (selectedAnswer.field) {
        selectedAnswer.field.classList.add("is-wrong");
      }

      const reason = wrongReason || selectedAnswer.reason || "Not quite — try another answer.";
      const hintMessage = getHintMessage(hints, attempt);
      renderFeedback(feedback, `${reason}${hintMessage}`, "is-wrong");
    };

    options.forEach((option) => {
      option.addEventListener("click", () => {
        const isCorrect = isCorrectOption(option);
        const reason = option.dataset.feedback || "That choice does not match the expected answer.";

        handleAnswer({ isCorrect, option, reason });
      });
    });

    if (textInput && submitButton) {
      const rules = parseRules(textInput.dataset.rules || quiz.dataset.rules);
      const patterns = parsePatterns(textInput.dataset.patterns || quiz.dataset.correctPatterns || quiz.dataset.answerPatterns);

      const validateAnswer = (rawAnswer) => {
        const userAnswer = normalizeAnswer(rawAnswer);
        return patterns.some((pattern) => {
          const normalizedPattern = normalizeAnswer(pattern);
          return normalizedPattern === userAnswer || collapseWhitespace(normalizedPattern) === collapseWhitespace(userAnswer);
        });
      };

      submitButton.addEventListener("click", (event) => {
        event.preventDefault();
        const rawAnswer = textInput.value;
        let match = false;
        let missingTokens = [];

        if (rules.length) {
          const result = validateLogicalExpression(rawAnswer, rules);
          match = result.isValid;
          missingTokens = result.missing;
        } else {
          match = validateAnswer(rawAnswer);
        }
        let reason = textInput.dataset.feedback || quiz.dataset.feedback || "Your answer isn't quite right yet.";

        if (!match && missingTokens.length) {
          reason = "You're missing: " + missingTokens.join(", ");
        }
        handleAnswer({ isCorrect: match, field: textInput, button: submitButton, reason }, reason);
      });

      textInput.addEventListener("keydown", (event) => {
        if (event.key !== "Enter") return;

        const target = event.target;
        const isTextarea = target.tagName === "TEXTAREA";

        // Allow normal Enter inside textarea (newline)
        if (isTextarea && !event.ctrlKey && !event.metaKey) {
          return;
        }

        // Submit for:
        // - input[type=text]  → Enter
        // - textarea          → Ctrl+Enter / Cmd+Enter
        event.preventDefault();
        submitButton.click();
      });
    }
  });
}

function pylLearnComplete() {
  const btn = document.getElementById("mark-complete-btn");
  if (!btn) return;
  if (btn._pylearnCompleteInitialized) return;
  btn._pylearnCompleteInitialized = true;

  const form = btn.closest("form");
  if (!form) return;

  const csrfToken = form.querySelector("[name=csrfmiddlewaretoken]")?.value;
  const completeUrl = form.dataset.completeUrl;
  let isSaving = false;

  if (!csrfToken || !completeUrl) return;

  btn.addEventListener("click", async (e) => {
    e.preventDefault();
    if (isSaving) return;

    isSaving = true;
    btn.disabled = true;
    btn.textContent = "Saving...";

    try {
      const res = await fetch(completeUrl, {
        method: "POST",
        headers: {
          "X-CSRFToken": csrfToken,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({}),
      });

      if (!res.ok) throw new Error("Network error");

      const data = await res.json();
      if (!data.success) {
        isSaving = false;
        btn.disabled = false;
        btn.textContent = "Mark complete & continue →";
        console.error("Save failed:", data.error);
        return; // Do not fallback to form submit if backend rejected it
      }

      // Change text -> dynamic completion message
      const messages = [
        "Nice! You're getting this 🔥",
        "Great job — keep going 🚀",
        "Solid work! Ready for next?",
        "You're on fire! 🔥",
        "Excellent! Let's move on 💪",
        "Keep it up! You've got this! 🌟",
        "Fantastic! You're killing it! 🎯",
        "You're on a roll! Keep going! 🚀"
      ];

      const msg = messages[Math.floor(Math.random() * messages.length)];

      btn.textContent = "✓ " + msg;
      btn.classList.add("is-complete");

      // Show the badge if exists
      const badge = document.querySelector("[data-pylearn-completed-badge]");
      if (badge) badge.hidden = false;

      // Update sidebar: current lesson add class "done"
      if (data.completed_slug) {
        const currentItem = document.querySelector(`.pylearn-lesson-list__item[data-lesson-slug="${data.completed_slug}"]`);
        if (currentItem) {
          currentItem.classList.add("done", "pylearn-lesson-list__item--done");
          const icon = currentItem.querySelector(".pylearn-lesson-list__icon");
          if (icon) icon.textContent = "✓";
        }
      }

      // Update sidebar: next lesson remove "locked"
      if (data.next_slug) {
        const nextItem = document.querySelector(`.pylearn-lesson-list__item[data-lesson-slug="${data.next_slug}"]`);
        if (nextItem) {
          nextItem.classList.remove("locked", "pylearn-lesson-list__item--locked");

          const lockedLink = nextItem.querySelector(".pylearn-lesson-list__link--locked");
          if (lockedLink) {
            lockedLink.classList.remove("pylearn-lesson-list__link--locked");
            lockedLink.classList.add("pylearn-lesson-list__link");
            lockedLink.removeAttribute("aria-disabled");
            lockedLink.removeAttribute("title");

            const icon = lockedLink.querySelector(".pylearn-lesson-list__icon");
            if (icon) icon.textContent = "○";

            lockedLink.style.cursor = "pointer";
            lockedLink.onclick = () => {
              window.location.href = nextItem.dataset.lessonUrl || `/learn/python/${data.next_slug}/`;
            };

            lockedLink.scrollIntoView({ block: "nearest", behavior: "smooth" });

            // Optional: highlight next lesson briefly
            if (typeof lockedLink.animate === "function") {
              lockedLink.animate(
                [
                  { backgroundColor: "rgba(34, 197, 94, 0.18)" },
                  { backgroundColor: "transparent" },
                ],
                { duration: 900, easing: "ease-out" }
              );
            }

            const nextLink = nextItem.querySelector(".pylearn-lesson-list__link");

            if (nextLink) {
              nextLink.scrollIntoView({ block: "center", behavior: "smooth" });

              nextLink.classList.add("pylearn-next-highlight");

              setTimeout(() => {
                nextLink.classList.remove("pylearn-next-highlight");
              }, 1800);
            }
          }
        }
      }

      // Update progress bar
      if (Number.isFinite(data.progress_percent)) {
        const percent = Math.max(0, Math.min(100, data.progress_percent));
        
        // As per user request: document.querySelector(".pylearn-progress-bar").style.width
        const progressBar = document.querySelector(".pylearn-progress-bar");
        if (progressBar) {
          progressBar.style.width = percent + "%";
          progressBar.setAttribute("aria-valuenow", String(percent));

          progressBar.setAttribute("data-active", "true");

          setTimeout(() => {
            progressBar.removeAttribute("data-active");
          }, 600);
        }
      }

      // Confetti celebration
      if (window.confetti) {
        const duration = 1200;
        const end = Date.now() + duration;

        const colors = ['#22c55e', '#3b82f6', '#f59e0b'];

        (function frame() {
          confetti({
            particleCount: 3,
            angle: 60,
            spread: 70,
            origin: { x: 0 },
            colors
          });

          confetti({
            particleCount: 3,
            angle: 120,
            spread: 70,
            origin: { x: 1 },
            colors
          });

          if (Date.now() < end) {
            requestAnimationFrame(frame);
          }
        })();
      }

    } catch (err) {
      isSaving = false;
      btn.disabled = false;
      btn.textContent = "Mark complete & continue →";
      // fallback to standard post only on network/unexpected error
      form.submit();
    }
  });
}

function initPylearn() {
  pylLearnSidebar();
  pylLearnTheme();
  pylLearnCopy();
  pylLearnQuiz();
  pylLearnComplete();
}

document.addEventListener("DOMContentLoaded", initPylearn);

window.addEventListener("pageshow", (event) => {
  if (event.persisted) {
    initPylearn();
  }
});