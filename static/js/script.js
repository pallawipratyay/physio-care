document.addEventListener("DOMContentLoaded", () => {
    if (window.AOS) {
        AOS.init({ duration: 700, once: true, offset: 80 });
    }

    const loader = document.getElementById("loadingScreen");
    if (loader) {
        window.setTimeout(() => loader.classList.add("is-hidden"), 450);
    }

    document.querySelectorAll("[data-count]").forEach((node) => {
        const target = Number(node.dataset.count);
        const duration = 1200;
        const start = performance.now();
        const tick = (now) => {
            const progress = Math.min((now - start) / duration, 1);
            node.textContent = `${Math.floor(target * progress)}+`;
            if (progress < 1) requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
    });

    const modal = document.getElementById("appointmentModal");
    document.querySelectorAll("[data-open-appointment]").forEach((button) => {
        button.addEventListener("click", () => {
            modal?.classList.add("is-open");
            modal?.setAttribute("aria-hidden", "false");
        });
    });
    document.querySelectorAll("[data-close-appointment]").forEach((button) => {
        button.addEventListener("click", () => {
            modal?.classList.remove("is-open");
            modal?.setAttribute("aria-hidden", "true");
        });
    });
    modal?.addEventListener("click", (event) => {
        if (event.target === modal) {
            modal.classList.remove("is-open");
            modal.setAttribute("aria-hidden", "true");
        }
    });

    document.querySelector("[data-back-to-top]")?.addEventListener("click", () => {
        window.scrollTo({ top: 0, behavior: "smooth" });
    });
});
