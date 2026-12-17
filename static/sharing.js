// Render locally so multilingual names and rupee amounts use the device's fonts.
function pdfButton(label) {
  return `<button type="button" class="secondary" id="make-pdf">${label} PDF</button>`;
}

function bindPdf(getReport) {
  listen('make-pdf', () => {
    const report = getReport();
    const file = new File([reportPDF(report)], report.title + '.pdf', {type:'application/pdf'});
    const canShare = navigator.canShare?.({files:[file]});
    moneyDialog(report.title, `<p>${safe(report.party)}</p><p>${safe(report.detail)}</p>
      <p id="pdf-help" role="status">${canShare ? 'Choose WhatsApp or another app to share the PDF.' : 'Download the PDF and attach it in WhatsApp.'}</p>
      <div class="money-account-actions">
        ${canShare ? '<button id="share-pdf" type="button" class="primary">Share PDF</button>' : ''}
        <button id="download-pdf" type="button" class="secondary">Download PDF</button>
      </div>`);
    if (canShare) listen('share-pdf', async () => {
      try { await navigator.share({files:[file]}); }
      catch (error) {
        if (error.name !== 'AbortError') document.querySelector('#pdf-help').textContent = 'Download the PDF and attach it in WhatsApp.';
      }
    });
    listen('download-pdf', () => {
      const link = document.createElement('a');
      link.href = URL.createObjectURL(file);
      link.download = file.name;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    });
  });
}

function reportPDF({title, party, detail, totals, columns, rows}) {
  const canvas = document.createElement('canvas');
  canvas.width = 1190;
  canvas.height = 1684;
  const ctx = canvas.getContext('2d');
  const text = (value,x,y,width,size=22,bold=false,color='#142940') => {
    ctx.fillStyle = color;
    ctx.font = (bold ? 'bold ' : '') + size + 'px sans-serif';
    ctx.fillText(String(value ?? '—'),x,y,width);
  };
  const tableRow = (cells,y,bold=false) => cells.forEach((cell,i) => {
    const width = 1050 / columns.length;
    text(cell,70+i*width,y,width-14,21,bold);
  });
  const count = Math.max(1,Math.ceil(rows.length/22));
  const parts = [];
  const offsets = [0];
  let length = 0;
  // All non-image content is ASCII, so string lengths are byte offsets.
  function write(data) { parts.push(data); length += data.length; }
  function object(body, bytes) {
    const id = offsets.length;
    offsets.push(length);
    write(id+' 0 obj\n<< '+body);
    if (bytes) {
      write(' /Length '+bytes.length+' >>\nstream\n');
      write(bytes);
      write('\nendstream');
    } else write(' >>');
    write('\nendobj\n');
  }
  write('%PDF-1.4\n');
  object('/Type /Catalog /Pages 2 0 R');
  object('/Type /Pages /Count '+count+' /Kids ['+Array.from({length:count},(_,i)=>(3+i*3)+' 0 R').join(' ')+']');
  for (let i=0;i<count;i++) {
    ctx.fillStyle = 'white';
    ctx.fillRect(0,0,1190,1684);
    text(session.station,70,90,1050,28,true,'#05608b');
    text(title,70,165,1050,48,true);
    text(party,70,229,1050,32,true);
    text(detail,70,275,1050,24);
    ctx.fillStyle = '#e5f5fc';
    ctx.fillRect(60,320,1070,130);
    totals.forEach(([label,value],j) => {
      const width = 1040/totals.length;
      text(label,85+j*width,367,width-25);
      text(money(value),85+j*width,415,width-25,31,true);
    });
    tableRow(columns,525,true);
    rows.slice(i*22,i*22+22).forEach((row,j) => {
      ctx.fillStyle = '#dae6ef';
      ctx.fillRect(70,542+j*46,1050,1);
      tableRow(row,575+j*46);
    });
    if (!rows.length) text('No transactions recorded',70,575,800);
    text('Page '+(i+1)+' of '+count,70,1610,1050,20);
    const jpeg = Uint8Array.from(atob(canvas.toDataURL('image/jpeg',0.9).split(',')[1]), c=>c.charCodeAt(0));
    const page = offsets.length;
    object(`/Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /XObject << /Img ${page+1} 0 R >> >> /Contents ${page+2} 0 R`);
    object('/Type /XObject /Subtype /Image /Width 1190 /Height 1684 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode',jpeg);
    object('', 'q 595 0 0 842 0 0 cm /Img Do Q');
  }
  const start = length;
  write('xref\n0 '+offsets.length+'\n0000000000 65535 f \n');
  for (const offset of offsets.slice(1)) write(String(offset).padStart(10,'0')+' 00000 n \n');
  write(`trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`);
  return new Blob(parts,{type:'application/pdf'});
}
