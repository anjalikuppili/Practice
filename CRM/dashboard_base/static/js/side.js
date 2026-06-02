document.addEventListener("DOMContentLoaded", function () {

    // ======= SIDEBAR ELEMENTS =======
    const sidebarToggle = document.getElementById("sidebarToggle");
    const closeSidebarBtn = document.getElementById("closeSidebarBtn");
    const sidebar = document.getElementById("sidebar");
    const sidebarOverlay = document.getElementById("sidebarOverlay");

    function closeSidebar() {
        if (sidebar) sidebar.classList.remove("active");
        if (sidebarOverlay) sidebarOverlay.classList.remove("active");
        if (sidebarToggle) sidebarToggle.classList.remove("active");
        document.body.style.overflow = "auto";
    }

    // Helper to notify other components (like Chart.js) that layout changed
    function notifyLayoutChange() {
        setTimeout(() => {
            window.dispatchEvent(new Event('resize'));
        }, 320); 
    }

    // ======= FORMAT LOGIN TIME =======
    const loginTimeElement = document.getElementById("loginTime");

    if (loginTimeElement) {
        const isoString = loginTimeElement.dataset.login;

        if (isoString) {
            const loginDate = new Date(isoString);

            loginTimeElement.textContent = loginDate.toLocaleString(undefined, {
                hour: "2-digit",
                minute: "2-digit",
                day: "2-digit",
                month: "short",
                year: "numeric"
            });

            startSessionTimer(loginDate);
        }
    }

    // ======= SIDEBAR TOGGLE =======
    if (sidebarToggle && sidebar && sidebarOverlay) {

        sidebarToggle.addEventListener("click", function (event) {

            event.stopPropagation();

            // MOBILE MODE
            if (window.innerWidth <= 768) {

                sidebar.classList.add("active");
                sidebarOverlay.classList.add("active");
                sidebarToggle.classList.add("active");
                document.body.style.overflow = "hidden";

            }

            // DESKTOP / LAPTOP MODE
            else {

                document.body.classList.toggle("sidebar-hidden");

                // SAVE STATE
                if (document.body.classList.contains("sidebar-hidden")) {
                    localStorage.setItem("sidebarState", "hidden");
                } else {
                    localStorage.setItem("sidebarState", "expanded");
                }
                
                // Force immediate recalculation of calc() widths
                window.dispatchEvent(new Event('resize'));
                // And again after transition
                notifyLayoutChange();

            }

        });

    }

    // ======= CLOSE SIDEBAR BUTTON =======
    if (closeSidebarBtn) {
        closeSidebarBtn.addEventListener("click", function (event) {
            event.stopPropagation();
            closeSidebar();
        });
    }

    // ======= RESIZE: reset mobile state when going desktop =======
    var resizeTimer;
    window.addEventListener("resize", function () {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(function () {
            const width = window.innerWidth;
            if (width > 768) {
                // Close mobile overlay / active class
                closeSidebar();
                // Restore scroll in case it was locked
                document.body.style.overflow = "";
            }
        }, 120);
    });

    // ======= CLOSE SIDEBAR WHEN CLICKING OVERLAY =======
    if (sidebarOverlay) {
        sidebarOverlay.addEventListener("click", function () {
            if (window.innerWidth <= 768) {
                closeSidebar();
            }
        });
    }

    // ======= CLOSE SIDEBAR WHEN CLICKING MENU ITEM =======
    if (sidebar) {
        const sidebarMenu = document.querySelector(".sidebar-menu");

        if (sidebarMenu) {
            sidebarMenu.addEventListener("click", function (e) {
                const link = e.target.closest('a:not([data-toggle="submenu"])');
                if (!link) return;

                if (window.innerWidth <= 768) {
                    closeSidebar();
                }
            });
        }
    }

    // ======= CLICK FEEDBACK =======
    document.querySelectorAll(".menu-link").forEach(link => {
        link.addEventListener("click", function () {
            document.querySelectorAll(".menu-item").forEach(i => i.classList.remove("clicked"));
            const parent = this.closest(".menu-item");
            if (parent) parent.classList.add("clicked");
        });
    });

    // ======= SUBMENU TOGGLE =======
    document.querySelectorAll('[data-toggle="submenu"]').forEach((menuLink) => {
        menuLink.addEventListener("click", function (event) {
            if (document.body.classList.contains("sidebar-hidden")) {
                return;
            }

            event.preventDefault();
            event.stopPropagation();

            const parentItem = this.closest(".menu-item");
            if (!parentItem) return;

            // Close other open submenus for a cleaner accordion effect
            document.querySelectorAll(".menu-item.has-submenu").forEach((item) => {
                if (item !== parentItem) {
                    item.classList.remove("active");
                }
            });

            // Toggle active class on the clicked item
            parentItem.classList.toggle("active");
        });
    });

});


// ======= SESSION TIMER FUNCTION =======
function startSessionTimer(loginDate) {

    const sessionTimerElement = document.getElementById("sessionTimer");
    if (!sessionTimerElement) return;

    function updateTimer() {

        const now = new Date();
        const diff = Math.floor((now - loginDate) / 1000);

        const hours = Math.floor(diff / 3600);
        const minutes = Math.floor((diff % 3600) / 60);
        const seconds = diff % 60;

        sessionTimerElement.textContent =
            `${hours.toString().padStart(2, "0")}:` +
            `${minutes.toString().padStart(2, "0")}:` +
            `${seconds.toString().padStart(2, "0")}`;

        setTimeout(updateTimer, 1000);

    }

    updateTimer();

}
