/** Salva un file nel computer di chi guarda (l'URL temporaneo si revoca subito dopo). */
export function salvaFile(file: Blob, nome: string): void {
  const url = URL.createObjectURL(file);
  const a = document.createElement("a");
  a.href = url;
  a.download = nome;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
