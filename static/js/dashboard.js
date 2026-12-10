/**
 * Dashboard UI - Enhanced Frontend Interactions
 * Sidebar toggle, delete confirmation modal, tooltips, active menu highlighting
 */
document.addEventListener("DOMContentLoaded", () => {
    "use strict";

    // ===== 1. SIDEBAR TOGGLE (Mobile) =====
    const sidebar = document.getElementById("sidebar");
    const sidebarToggle = document.getElementById("sidebarToggle");
    const sidebarOverlay = document.getElementById("sidebarOverlay");

    function openSidebar() {
        sidebar.classList.add("open");
        sidebarOverlay.classList.add("active");
        document.body.style.overflow = "hidden";
    }

    function closeSidebar() {
        sidebar.classList.remove("open");
        sidebarOverlay.classList.remove("active");
        document.body.style.overflow = "";
    }

    if (sidebarToggle) {
        sidebarToggle.addEventListener("click", () => {
            if (sidebar.classList.contains("open")) {
                closeSidebar();
            } else {
                openSidebar();
            }
        });
    }

    if (sidebarOverlay) {
        sidebarOverlay.addEventListener("click", closeSidebar);
    }

    // Close sidebar on window resize above breakpoint
    window.addEventListener("resize", () => {
        if (window.innerWidth >= 768 && sidebar.classList.contains("open")) {
            closeSidebar();
        }
    });

    // Close sidebar when clicking a nav link (mobile)
    if (sidebar) {
        sidebar.querySelectorAll("nav a, .sidebar-footer a").forEach((link) => {
            link.addEventListener("click", () => {
                if (window.innerWidth < 768) {
                    closeSidebar();
                }
            });
        });
    }

    // ===== 2. ACTIVE MENU HIGHLIGHTING =====
    const currentPath = window.location.pathname;
    const isPatientSubpage = currentPath.includes("/view_appointment")
        || currentPath.includes("/edit_appointment")
        || currentPath.includes("/followup")
        || currentPath.includes("/patient_report")
        || currentPath === "/patients"
        || currentPath.startsWith("/patients/");

    sidebar.querySelectorAll("nav a").forEach((link) => {
        link.classList.remove("active");
        const linkText = link.textContent.trim();
        const href = link.getAttribute("href") || "";

        if (currentPath === "/dashboard") {
            // On dashboard page, only highlight "Dashboard"
            if (linkText === "Dashboard" && href === "/dashboard") {
                link.classList.add("active");
            }
        } else if (isPatientSubpage) {
            // On patient detail/edit pages, highlight "Patients"
            if (linkText === "Patients") {
                link.classList.add("active");
            }
        } else if (currentPath.includes("/add_appointment") && href.includes("/add_appointment")) {
            link.classList.add("active");
        } else if (currentPath.includes("/reports") && href.includes("/reports")) {
            link.classList.add("active");
        }
    });

    // ===== 3. DELETE CONFIRMATION MODAL =====
    const deleteModal = document.getElementById("deleteModal");
    const confirmDeleteBtn = document.getElementById("confirmDeleteBtn");

    if (deleteModal) {
        // When modal is shown, set the delete URL
        deleteModal.addEventListener("show.bs.modal", (event) => {
            const button = event.relatedTarget; // the button that triggered the modal
            if (button) {
                const deleteUrl = button.getAttribute("data-delete-url");
                if (deleteUrl && confirmDeleteBtn) {
                    confirmDeleteBtn.setAttribute("href", deleteUrl);
                }
            }
        });

        // Reset confirm link when modal is hidden
        deleteModal.addEventListener("hidden.bs.modal", () => {
            if (confirmDeleteBtn) {
                confirmDeleteBtn.setAttribute("href", "#");
            }
        });
    }

    // ===== 4. BOOTSTRAP TOOLTIPS =====
    const tooltipTriggerList = document.querySelectorAll('[data-bs-toggle="tooltip"]');
    if (tooltipTriggerList.length > 0 && typeof bootstrap !== "undefined" && bootstrap.Tooltip) {
        [...tooltipTriggerList].map((el) => new bootstrap.Tooltip(el));
    }
});

