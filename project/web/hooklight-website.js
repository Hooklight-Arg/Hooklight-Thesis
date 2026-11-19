var menuToggle = document.querySelector(".menu-toggle");
var mainNavigation = document.querySelector(".main-navigation");
var siteHeader = document.querySelector(".site-header");

function syncHeaderState() {
  if (!siteHeader) return;
  siteHeader.classList.toggle("is-scrolled", window.scrollY > 12);
}

syncHeaderState();
window.addEventListener("scroll", syncHeaderState, { passive: true });

function setMenu(open) {
  if (!menuToggle || !mainNavigation) return;
  menuToggle.setAttribute("aria-expanded", String(open));
  mainNavigation.classList.toggle("is-open", open);
  document.body.classList.toggle("menu-open", open);
}

var navDropdowns = Array.from(document.querySelectorAll(".nav-dropdown"));

function setNavDropdown(dropdown, open) {
  var toggle = dropdown.querySelector(".nav-dropdown-toggle");
  dropdown.classList.toggle("is-open", open);
  if (toggle) toggle.setAttribute("aria-expanded", String(open));
}

function closeNavDropdowns(except) {
  navDropdowns.forEach(function(dropdown) {
    if (dropdown !== except) setNavDropdown(dropdown, false);
  });
}

navDropdowns.forEach(function(dropdown) {
  var toggle = dropdown.querySelector(".nav-dropdown-toggle");
  if (!toggle) return;

  toggle.addEventListener("click", function(event) {
    event.stopPropagation();
    var willOpen = toggle.getAttribute("aria-expanded") !== "true";
    closeNavDropdowns(dropdown);
    setNavDropdown(dropdown, willOpen);
  });

  dropdown.querySelectorAll("a").forEach(function(link) {
    link.addEventListener("click", function() { setNavDropdown(dropdown, false); });
  });
});

document.addEventListener("click", function(event) {
  if (!event.target.closest(".nav-dropdown")) closeNavDropdowns();
});

if (menuToggle && mainNavigation) {
  menuToggle.addEventListener("click", function() {
    setMenu(menuToggle.getAttribute("aria-expanded") !== "true");
  });

  mainNavigation.querySelectorAll("a").forEach(function(link) {
    link.addEventListener("click", function() { setMenu(false); });
  });

  document.addEventListener("keydown", function(event) {
    if (event.key === "Escape") {
      if (document.querySelector("dialog[open]")) return;
      var openDropdown = document.querySelector(".nav-dropdown.is-open");
      if (openDropdown) {
        var openDropdownToggle = openDropdown.querySelector(".nav-dropdown-toggle");
        setNavDropdown(openDropdown, false);
        if (openDropdownToggle) openDropdownToggle.focus();
      } else if (menuToggle.getAttribute("aria-expanded") === "true") {
        setMenu(false);
        menuToggle.focus();
      }
    }
  });

  document.querySelector("[data-product-access]")?.addEventListener("click", function() {
    setMenu(false);
    closeNavDropdowns();
  });

  window.addEventListener("resize", function() {
    closeNavDropdowns();
    if (window.innerWidth > 820) setMenu(false);
  });
}

var heroVideo = document.querySelector(".hero-video");
var reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

function syncHeroVideoMotion() {
  if (!heroVideo) return;
  if (reducedMotion.matches) {
    heroVideo.pause();
  } else {
    heroVideo.play().catch(function() {});
  }
}

if (heroVideo) {
  syncHeroVideoMotion();
  reducedMotion.addEventListener("change", syncHeroVideoMotion);
}

var solutionsTrack = document.querySelector("#solutions-track");
var solutionCards = solutionsTrack ? Array.from(solutionsTrack.querySelectorAll(".solution-card")) : [];
var solutionPrevious = document.querySelector(".carousel-arrow-prev");
var solutionNext = document.querySelector(".carousel-arrow-next");
var carouselFrame = 0;

function solutionCardPosition(card) {
  return card.offsetLeft - solutionsTrack.offsetLeft;
}

function currentSolutionIndex() {
  var closestIndex = 0;
  var closestDistance = Infinity;

  solutionCards.forEach(function(card, index) {
    var distance = Math.abs(solutionCardPosition(card) - solutionsTrack.scrollLeft);
    if (distance < closestDistance) {
      closestDistance = distance;
      closestIndex = index;
    }
  });

  return closestIndex;
}

function syncSolutionCarousel() {
  if (!solutionsTrack || solutionCards.length === 0) return;
  var maximumScroll = solutionsTrack.scrollWidth - solutionsTrack.clientWidth;

  if (solutionPrevious) solutionPrevious.disabled = solutionsTrack.scrollLeft <= 2;
  if (solutionNext) solutionNext.disabled = solutionsTrack.scrollLeft >= maximumScroll - 2;
}

function goToSolution(index) {
  if (!solutionsTrack || solutionCards.length === 0) return;
  var safeIndex = Math.max(0, Math.min(index, solutionCards.length - 1));
  solutionsTrack.scrollTo({ left: solutionCardPosition(solutionCards[safeIndex]), behavior: "smooth" });
}

if (solutionsTrack && solutionCards.length > 0) {
  if (solutionPrevious) {
    solutionPrevious.addEventListener("click", function() {
      goToSolution(currentSolutionIndex() - 1);
    });
  }

  if (solutionNext) {
    solutionNext.addEventListener("click", function() {
      goToSolution(currentSolutionIndex() + 1);
    });
  }

  solutionsTrack.addEventListener("scroll", function() {
    window.cancelAnimationFrame(carouselFrame);
    carouselFrame = window.requestAnimationFrame(syncSolutionCarousel);
  }, { passive: true });

  solutionsTrack.addEventListener("keydown", function(event) {
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      goToSolution(currentSolutionIndex() + (event.key === "ArrowRight" ? 1 : -1));
    }
  });

  window.addEventListener("resize", syncSolutionCarousel);
  syncSolutionCarousel();
}

var themeToggle = document.querySelector(".theme-toggle");

function syncThemeToggle() {
  if (!themeToggle) return;
  var isDark = document.documentElement.dataset.theme === "dark";
  themeToggle.setAttribute("aria-pressed", String(isDark));
  themeToggle.setAttribute("aria-label", isDark ? "Activar tema claro" : "Activar tema oscuro");
  var icon = themeToggle.querySelector(".theme-toggle-icon");
  var label = themeToggle.querySelector(".theme-toggle-label");
  if (icon) icon.textContent = isDark ? "☀" : "☾";
  if (label) label.textContent = isDark ? "Tema claro" : "Tema oscuro";
}

if (themeToggle) {
  syncThemeToggle();
  themeToggle.addEventListener("click", function() {
    var nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";

    function applyTheme() {
      document.documentElement.dataset.theme = nextTheme;
      localStorage.setItem("hooklight-theme", nextTheme);
      syncThemeToggle();
    }

    if (document.startViewTransition && !reducedMotion.matches) {
      document.startViewTransition(applyTheme);
    } else {
      applyTheme();
    }
  });
}

var revealTargets = document.querySelectorAll(
  ".solutions-heading, .solutions-carousel, .plans-heading, .plans-grid, .security-layout, .faq-heading, .faq-list, .contact-layout"
);

if ("IntersectionObserver" in window) {
  var revealObserver = new IntersectionObserver(function(entries, observer) {
    entries.forEach(function(entry) {
      if (!entry.isIntersecting) return;
      entry.target.classList.add("is-visible");
      observer.unobserve(entry.target);
    });
  }, { threshold: 0.12, rootMargin: "0px 0px -40px" });

  revealTargets.forEach(function(target) {
    target.classList.add("reveal-item");
    revealObserver.observe(target);
  });
}

var interactiveSurfaces = Array.from(document.querySelectorAll(
  ".hero-video-shell, .plan-card, .solution-card, .security-list article, .contact-form"
));
var supportsPointerEffects = window.matchMedia("(hover: hover) and (pointer: fine)");

if (supportsPointerEffects.matches) {
  interactiveSurfaces.forEach(function(surface) {
    surface.addEventListener("pointermove", function(event) {
      var surfaceBounds = surface.getBoundingClientRect();
      var pointerX = event.clientX - surfaceBounds.left;
      var pointerY = event.clientY - surfaceBounds.top;
      surface.style.setProperty("--pointer-x", pointerX + "px");
      surface.style.setProperty("--pointer-y", pointerY + "px");

      if (surface.classList.contains("solution-card")) {
        var horizontalRatio = pointerX / surfaceBounds.width - 0.5;
        var verticalRatio = pointerY / surfaceBounds.height - 0.5;
        surface.style.setProperty("--tilt-x", (-verticalRatio * 4).toFixed(2) + "deg");
        surface.style.setProperty("--tilt-y", (horizontalRatio * 4).toFixed(2) + "deg");
      }
    });

    surface.addEventListener("pointerleave", function() {
      surface.style.removeProperty("--pointer-x");
      surface.style.removeProperty("--pointer-y");
      surface.style.removeProperty("--tilt-x");
      surface.style.removeProperty("--tilt-y");
    });
  });
}

var heroTypewriterWord = document.querySelector(".hero-typewriter-word");
var heroTypewriterWords = ["actuar", "confiar", "transferir", "responder"];
var heroTypewriterTimer = null;
var heroTypewriterIndex = 0;
var heroTypewriterCharacter = heroTypewriterWords[0].length;
var heroTypewriterDeleting = true;

function runHeroTypewriter() {
  if (!heroTypewriterWord || reducedMotion.matches) return;

  var currentWord = heroTypewriterWords[heroTypewriterIndex];

  if (heroTypewriterDeleting) {
    heroTypewriterCharacter -= 1;
    heroTypewriterWord.textContent = currentWord.slice(0, heroTypewriterCharacter);

    if (heroTypewriterCharacter === 0) {
      heroTypewriterDeleting = false;
      heroTypewriterIndex = (heroTypewriterIndex + 1) % heroTypewriterWords.length;
      heroTypewriterTimer = window.setTimeout(runHeroTypewriter, 320);
      return;
    }

    heroTypewriterTimer = window.setTimeout(runHeroTypewriter, 58);
    return;
  }

  currentWord = heroTypewriterWords[heroTypewriterIndex];
  heroTypewriterCharacter += 1;
  heroTypewriterWord.textContent = currentWord.slice(0, heroTypewriterCharacter);

  if (heroTypewriterCharacter === currentWord.length) {
    heroTypewriterDeleting = true;
    heroTypewriterTimer = window.setTimeout(runHeroTypewriter, 1500);
    return;
  }

  heroTypewriterTimer = window.setTimeout(runHeroTypewriter, 92);
}

function syncHeroTypewriterMotion() {
  if (!heroTypewriterWord) return;
  window.clearTimeout(heroTypewriterTimer);
  heroTypewriterIndex = 0;
  heroTypewriterCharacter = heroTypewriterWords[0].length;
  heroTypewriterDeleting = true;
  heroTypewriterWord.textContent = heroTypewriterWords[0];

  if (!reducedMotion.matches) {
    heroTypewriterTimer = window.setTimeout(runHeroTypewriter, 1600);
  }
}

syncHeroTypewriterMotion();
reducedMotion.addEventListener("change", syncHeroTypewriterMotion);

if (["127.0.0.1", "localhost"].includes(location.hostname) && location.port === "8765") {
  document.querySelectorAll("[data-partner-signin]").forEach(function(link) {
    var destination = new URL(link.href);
    destination.port = "8010";
    link.href = destination.href;
  });
}

var contactForm = document.querySelector("#contact-form");
if (contactForm) {
  var contactStatus = document.querySelector("#contact-status");
  var contactSubmit = contactForm.querySelector('[type="submit"]');
  var apiBase = document.querySelector('meta[name="hooklight-api-base"]')?.content ||
    (["127.0.0.1", "localhost"].includes(location.hostname) && location.port === "8765"
      ? "http://127.0.0.1:8010" : location.origin);
  contactForm.addEventListener("submit", async function(event) {
    event.preventDefault();
    if (contactSubmit.disabled) return;
    var payload = Object.fromEntries(new FormData(contactForm));
    payload.privacy_accepted = contactForm.elements.privacy_accepted.checked;
    contactSubmit.disabled = true;
    contactStatus.hidden = false;
    contactStatus.dataset.error = "false";
    contactStatus.textContent = "Enviando tu consulta…";
    try {
      var response = await fetch(apiBase + contactForm.getAttribute("action"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      if (!response.ok) {
        if (response.status === 429) throw new Error("Alcanzaste el límite de consultas. Volvé a intentar más tarde.");
        if (response.status === 422 || response.status === 413) throw new Error("Revisá los datos y el largo del mensaje.");
        throw new Error("Por ahora no pudimos enviar tu consulta. Volvé a intentar.");
      }
      var delivered = await response.json().catch(() => null);
      if (delivered?.received !== true) throw new Error("No pudimos confirmar el envío. Volvé a intentar.");
      contactForm.reset();
      contactStatus.textContent = "Recibimos tu consulta, te respondemos a la brevedad.";
    } catch (error) {
      contactStatus.dataset.error = "true";
      contactStatus.textContent = error instanceof TypeError
        ? "No pudimos conectarnos. Revisá tu conexión y volvé a intentar."
        : error.message;
    } finally {
      contactSubmit.disabled = false;
    }
  });
}

document.querySelectorAll("details.faq-item, details.plan-comparison").forEach(function(details, index) {
  var summary = details.querySelector("summary");
  var content = summary.nextElementSibling;
  if (!content) return;
  content.id = content.id || "accordion-panel-" + (index + 1);
  summary.setAttribute("aria-controls", content.id);
  var sync = () => summary.setAttribute("aria-expanded", String(details.open));
  sync();
  details.addEventListener("toggle", sync);
});

function showPlanComparison() {
  if (location.hash === "#comparar-planes") {
    var comparison = document.querySelector(".plan-comparison");
    if (comparison) comparison.open = true;
  }
}
showPlanComparison();
window.addEventListener("hashchange", showPlanComparison);

var currentYear = document.querySelector("#current-year");
if (currentYear) currentYear.textContent = String(new Date().getFullYear());
