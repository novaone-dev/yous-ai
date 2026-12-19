    (() => {
      "use strict";
      const apiUrlMeta = document.querySelector('meta[name="yous-contact-api-url"]');
      const CONTACT_API_URL = window.YOUS_CONTACT_API_URL || apiUrlMeta?.content || "https://yous-ai-backend.onrender.com";
      const form = document.getElementById("requestForm");
      const typeSelect = document.getElementById("inquiryType");
      const startedAt = document.getElementById("formStartedAt");
      const status = document.getElementById("contactStatus");
      const submitButton = document.getElementById("submitButton");
      const recipients = {
        partnership: "partnership.yousai@gmail.com",
        evaluation: "youssef.sylla.pro@gmail.com",
        data: "novaone.dev@gmail.com",
        research: "youssef.sylla.pro@gmail.com",
        general: "youssef.sylla.pro@gmail.com"

      };
      const params = new URLSearchParams(window.location.search);
      const requestedType = params.get("type");
      if (requestedType && Object.prototype.hasOwnProperty.call(recipients, requestedType)) typeSelect.value = requestedType;
      startedAt.value = String(Date.now());

      function showStatus(message, isError = false) {
        status.textContent = message;
        status.classList.toggle("error", isError);
        status.classList.add("visible");
        status.focus();
      }

      form.addEventListener("submit", async event => {
        event.preventDefault();
        status.classList.remove("visible", "error");
        if (!form.reportValidity()) return;
        const formData = new FormData(form);
        const payload = Object.fromEntries(formData.entries());
        payload.privacy_consent = document.getElementById("privacyConsent").checked;
        payload.source = "yous-ai-website";
        submitButton.disabled = true;
        submitButton.textContent = "Sending…";
        try {
          const response = await fetch(`${CONTACT_API_URL.replace(/\/$/, "")}/contact`, {
            method: "POST",
            headers: { "Content-Type": "application/json", "Accept": "application/json" },
            body: JSON.stringify(payload)
          });
          const result = await response.json().catch(() => ({}));
          if (!response.ok) throw new Error(result.error || `Request failed (${response.status})`);
          form.reset();
          startedAt.value = String(Date.now());
          typeSelect.value = "general";
          showStatus("Your enquiry has been received. The Yous AI team will follow up using the email address you provided.");
        } catch (error) {
          console.error("Contact submission failed:", error);
          const recipient = recipients[typeSelect.value] || recipients.general;
          showStatus(`The contact service is temporarily unavailable. Please email ${recipient} directly. We could not confirm delivery.`, true);
        } finally {
          submitButton.disabled = false;
          submitButton.textContent = "Send enquiry";
        }
      });
    })();
