/* ==========================================================================
   Online Public Services Portal — Frontend Logic
   Mỗi hàm tương ứng trực tiếp 1 bước trên sơ đồ kiến trúc để dễ trình bày vấn đáp:
     - requestPresignedUrl()  : Bước 3 (API Gateway -> Lambda: Upload URL)
     - uploadFileToS3()       : Bước 4 (Browser PUT thẳng file lên S3 private)
     - submitDossier()        : Bước 5 (API Gateway -> Lambda: Submit -> DynamoDB + Step Functions)
     - trackDossier()         : Luồng A (API Gateway -> Lambda: Track -> Dossiers + ProcessingLogs)
     - submitReviewDecision() : Bước 11 (API Gateway -> Lambda: Review decision -> SendTaskSuccess)
   ========================================================================== */

// Địa chỉ gốc của Amazon API Gateway (thay bằng Invoke URL thật khi ghép hệ thống, không có dấu / ở cuối)
const API_BASE_URL = "https://1a31xxtt00.execute-api.us-east-1.amazonaws.com";
const MAX_PDF_SIZE_BYTES = 5 * 1024 * 1024; // 5 MB (5,242,880 bytes)
const DEFAULT_FILE_PROMPT =
  `<strong>Click to select a PDF file</strong> or drag &amp; drop here (PDF only, max 5 MB)`;

function validatePdfFile(file) {
  const lowerName = (file.name || "").toLowerCase();
  const isPdfExt = lowerName.endsWith(".pdf");
  const isPdfMime = !file.type || file.type === "application/pdf";
  if (!isPdfExt || !isPdfMime) {
    throw new Error("Only PDF files (.pdf) are allowed.");
  }
  if (file.size <= 0 || file.size > MAX_PDF_SIZE_BYTES) {
    throw new Error("PDF attachment must not exceed 5 MB.");
  }
}

// ==========================================================================
// 1. TIỆN ÍCH GIAO DIỆN (Chuyển Tab, hiển thị file đã chọn, hiển thị kết quả)
// ==========================================================================
function switchTab(tabId) {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabId);
  });
  document.querySelectorAll(".tab-content").forEach((section) => {
    section.classList.toggle("active", section.id === tabId);
  });
}

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

// Hiển thị tên và dung lượng file khi người dân chọn file đính kèm (chỉ có ở index.html)
const attachmentInput = document.getElementById("attachment");
if (attachmentInput) {
  attachmentInput.addEventListener("change", (e) => {
    const fileInfo = document.getElementById("file-info");
    if (e.target.files.length > 0) {
      const file = e.target.files[0];
      const sizeKB = (file.size / 1024).toFixed(1);
      fileInfo.innerHTML = `Selected: <strong>${file.name}</strong> (${sizeKB} KB)`;
    } else {
      fileInfo.innerHTML = DEFAULT_FILE_PROMPT;
    }
  });
}

function showResult(elementId, html, type = "") {
  const box = document.getElementById(elementId);
  box.className = `result-box ${type}`;
  box.innerHTML = html;
}

// ==========================================================================
// 2. CÁC HÀM GỌI API CỐT LÕI (Bám sát từng bước trên sơ đồ kiến trúc)
// ==========================================================================

// Bước 3: Xin Presigned URL từ Lambda: Upload URL
async function requestPresignedUrl(file) {
  const res = await fetch(`${API_BASE_URL}/upload-url`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      file_name: file.name,
      content_type: "application/pdf",
      file_size: file.size,
    }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || data.message || "Failed to get S3 Presigned URL");
  return data; // Trả về { upload_url, s3_key, expires_in }
}

// Bước 4: Tải file đính kèm trực tiếp lên S3 private bằng Presigned URL (không đi qua Lambda)
async function uploadFileToS3(uploadUrl, file) {
  const res = await fetch(uploadUrl, {
    method: "PUT",
    headers: { "Content-Type": "application/pdf" },
    body: file,
  });
  if (!res.ok) throw new Error("Failed to upload attachment to S3");
}

// Bước 5: Gửi thông tin hồ sơ -> lưu DynamoDB Dossiers & khởi chạy Step Functions
async function submitDossier(payload) {
  const res = await fetch(`${API_BASE_URL}/dossiers`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Dossier submission failed");
  return data;
}

// Luồng A: Tra cứu trạng thái hiện tại & lịch sử xử lý từ DynamoDB
async function trackDossier(dossierCode) {
  const res = await fetch(`${API_BASE_URL}/dossiers/${encodeURIComponent(dossierCode)}`);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Dossier not found");
  return data; // Trả về { dossier, logs }
}

// Bước 11–13: Cán bộ gửi quyết định kèm X-Officer-Key -> Lambda đọc task_token & gọi SendTaskSuccess
async function submitReviewDecision(dossierCode, payload, officerKey) {
  const res = await fetch(`${API_BASE_URL}/dossiers/${encodeURIComponent(dossierCode)}/review`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Officer-Key": officerKey,
    },
    body: JSON.stringify(payload),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || data.message || `Request failed (HTTP ${res.status})`);
  return data;
}

// ==========================================================================
// 3. XỬ LÝ SỰ KIỆN CHO 3 FORM
// ==========================================================================

// --- TAB 1: SUBMIT DOSSIER (index.html) ---
const submitForm = document.getElementById("submit-form");
if (submitForm) {
  submitForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("submit-btn");
    btn.disabled = true;
    showResult("submit-result", "Processing dossier submission...");

    try {
      const fileInput = document.getElementById("attachment");
      const attachments = [];

      // Nếu có file đính kèm -> kiểm tra PDF <= 5 MB, sau đó chạy Bước 3 (Get URL) và Bước 4 (PUT S3)
      if (fileInput.files.length > 0) {
        const file = fileInput.files[0];
        validatePdfFile(file);
        showResult("submit-result", "Step 3/5: Requesting secure S3 Presigned URL...");
        const { upload_url, s3_key } = await requestPresignedUrl(file);

        showResult("submit-result", "Step 4/5: Uploading attachment directly to private S3...");
        await uploadFileToS3(upload_url, file);

        attachments.push({ file_name: file.name, s3_key });
      }

      // Thực hiện Bước 5: Lưu hồ sơ & kích hoạt Step Functions
      showResult("submit-result", "Step 5/5: Saving dossier to DynamoDB & starting Step Functions...");
      const payload = {
        full_name: document.getElementById("full_name").value.trim(),
        phone: document.getElementById("phone").value.trim(),
        email: document.getElementById("email").value.trim(),
        procedure_type: document.getElementById("procedure_type").value,
        department: document.getElementById("department").value,
        attachments,
      };

      const data = await submitDossier(payload);

      showResult(
        "submit-result",
        `<strong>Dossier Submitted Successfully!</strong><br/>
         Dossier Code: <strong>${data.dossier_code}</strong> &nbsp;
         <span class="badge badge-${data.status}">${data.status}</span>
         <div class="quick-actions">
           <button type="button" class="btn btn-secondary" onclick="quickTrack('${data.dossier_code}')">
             Track This Dossier
           </button>
         </div>`,
        "success"
      );

      e.target.reset();
      document.getElementById("file-info").innerHTML = DEFAULT_FILE_PROMPT;
    } catch (err) {
      showResult("submit-result", `<strong>Error:</strong> ${err.message}`, "error");
    } finally {
      btn.disabled = false;
    }
  });
}

// --- TAB 2: TRACK DOSSIER ---
function renderWorkflowStepper(status) {
  const s1 = "done"; // Submitted luôn hoàn tất khi đã có hồ sơ
  const s2 = ["RECEIVED", "UNDER_REVIEW", "APPROVED", "REJECTED"].includes(status) ? "done" : "";
  const s3 =
    status === "UNDER_REVIEW"
      ? "current"
      : ["APPROVED", "REJECTED"].includes(status)
        ? "done"
        : "";
  const s4 = status === "APPROVED" ? "done" : status === "REJECTED" ? "rejected" : "";
  const s4Label = status === "REJECTED" ? "4. Rejected" : "4. Approved";

  return `
    <div class="stepper">
      <div class="step-item ${s1}">1. Submitted</div>
      <div class="step-item ${s2}">2. Intake (Received)</div>
      <div class="step-item ${s3}">3. Under Review</div>
      <div class="step-item ${s4}">${s4Label}</div>
    </div>`;
}

const trackForm = document.getElementById("track-form");
if (trackForm) {
  trackForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const code = document.getElementById("track_code").value.trim();
    const btn = document.getElementById("track-btn");
    btn.disabled = true;
    showResult("track-result", "Querying DynamoDB...");

    try {
      const trackData = await trackDossier(code);
      const d = trackData.dossier || {};
      const logs = trackData.logs || trackData.processing_history || [];

      const rows = logs
        .map(
          (log) => `
          <tr>
            <td>${log.timestamp || log.created_at || ""}</td>
            <td>${log.action || ""}</td>
            <td>${log.actor || ""}</td>
            <td>${log.old_status || ""} &rarr; <strong>${log.new_status || ""}</strong></td>
            <td>${log.note || ""}</td>
          </tr>`
        )
        .join("");

      showResult(
        "track-result",
        `${renderWorkflowStepper(d.status)}
         <div class="summary-grid">
           <div><strong>Dossier Code:</strong> ${d.dossier_code}</div>
           <div><strong>Current Status:</strong> <span class="badge badge-${d.status}">${d.status}</span></div>
           <div><strong>Applicant:</strong> ${d.full_name || ""}</div>
           <div><strong>Email:</strong> ${d.email || ""}</div>
           <div><strong>Procedure:</strong> ${d.procedure_type || ""}</div>
           <div><strong>Department:</strong> ${d.department || ""}</div>
         </div>
         <h3 style="margin-top:16px; font-size:1rem; color:#1e3a8a;">Processing History (ProcessingLogs)</h3>
         <table class="logs-table">
           <thead>
             <tr>
               <th>Timestamp</th>
               <th>Action</th>
               <th>Actor</th>
               <th>Status Change</th>
               <th>Note</th>
             </tr>
           </thead>
           <tbody>${rows || '<tr><td colspan="5">No processing logs recorded yet.</td></tr>'}</tbody>
         </table>`,
        "success"
      );
    } catch (err) {
      showResult("track-result", `<strong>Error:</strong> ${err.message}`, "error");
    } finally {
      btn.disabled = false;
    }
  });
}

// --- OFFICER REVIEW PORTAL (officer.html) ---
const reviewForm = document.getElementById("review-form");
if (reviewForm) {
  reviewForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const officerKey = document.getElementById("officer_key").value.trim();
    const code = document.getElementById("review_code").value.trim();
    const btn = document.getElementById("review-btn");
    btn.disabled = true;
    showResult("review-result", "Sending authenticated SendTaskSuccess callback to Step Functions...");

    try {
      const payload = {
        decision: document.getElementById("decision").value,
        actor: document.getElementById("actor").value.trim(),
        note: document.getElementById("note").value.trim(),
      };

      const data = await submitReviewDecision(code, payload, officerKey);

      showResult(
        "review-result",
        `<strong>${data.message}</strong><br/>
         Dossier Code: <strong>${data.dossier_code}</strong> &nbsp;
         <span class="badge badge-${data.decision}">${data.decision}</span>
         <div class="quick-actions">
           <a class="btn btn-secondary" href="index.html?code=${encodeURIComponent(data.dossier_code)}">
             View Updated Status &amp; Logs
           </a>
         </div>`,
        "success"
      );
    } catch (err) {
      showResult("review-result", `<strong>Error:</strong> ${err.message}`, "error");
    } finally {
      btn.disabled = false;
    }
  });
}

// Nút chuyển nhanh sang tab Track Status trên index.html
window.quickTrack = (code) => {
  const input = document.getElementById("track_code");
  if (!input || !trackForm) return;
  input.value = code;
  switchTab("track-tab");
  trackForm.dispatchEvent(new Event("submit"));
};

// Tự động tra cứu nếu mở index.html?code=HS-... từ cổng Cán bộ
const urlCode = new URLSearchParams(window.location.search).get("code");
if (urlCode && trackForm) {
  window.quickTrack(urlCode.trim());
}