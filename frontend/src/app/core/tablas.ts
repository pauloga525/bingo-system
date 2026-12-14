// Utilidades de tablas de bingo: matriz 5x5 y PDF dibujado con jsPDF.
import { jsPDF } from 'jspdf';

export const LETRAS = ['B', 'I', 'N', 'G', 'O'] as const;

export type Celda = number | string | null | undefined;

export interface Tabla {
  _id?: string;
  serial: string;
  matrix?: Celda[] | Celda[][];
  won?: boolean;
}

/** Normaliza la matriz a 5x5 (acepta 2D o plana). */
export const toMatrix = (matrix: Tabla['matrix']): Celda[][] => {
  const mat = Array.isArray(matrix) ? matrix : [];
  if (!mat.length) return Array.from({ length: 5 }, () => Array<Celda>(5).fill(''));
  if (!Array.isArray(mat[0])) {
    const flat = (mat as Celda[]).slice(0, 25);
    return Array.from({ length: 5 }, (_, r) => flat.slice(r * 5, r * 5 + 5));
  }
  return mat as Celda[][];
};

/** La celda central (null / 'FREE') se muestra como "LIBRE". */
export const cellText = (value: Celda): string =>
  value === null || value === undefined || value === '' || value === 'FREE'
    ? 'LIBRE'
    : String(value);

/** Genera un PDF con 2 tablas por página (sin capturas de pantalla). */
export const descargarTablasPDF = (tablas: Tabla[], titulo: string, archivo: string): void => {
  const pdf = new jsPDF({ unit: 'mm', format: 'a4' });
  const pageW = pdf.internal.pageSize.getWidth();
  const cell = 22;
  const left = (pageW - cell * 5) / 2;

  tablas.forEach((tabla, i) => {
    const slot = i % 2;
    if (i > 0 && slot === 0) pdf.addPage();
    let y = 15 + slot * 140;

    pdf.setFont('helvetica', 'bold');
    pdf.setFontSize(12);
    pdf.text(titulo, pageW / 2, y, { align: 'center' });
    y += 7;
    pdf.setFontSize(11);
    pdf.text(`Serial: ${tabla.serial || ''}`, pageW / 2, y, { align: 'center' });
    y += 6;

    LETRAS.forEach((l, c) => {
      pdf.setFillColor(37, 99, 235);
      pdf.rect(left + c * cell, y, cell, 10, 'F');
      pdf.setTextColor(255, 255, 255);
      pdf.setFontSize(14);
      pdf.text(l, left + c * cell + cell / 2, y + 7, { align: 'center' });
    });
    pdf.setTextColor(0, 0, 0);
    y += 10;

    toMatrix(tabla.matrix).forEach((row, r) => {
      row.forEach((value, c) => {
        const x = left + c * cell;
        const top = y + r * cell;
        pdf.rect(x, top, cell, cell);
        const texto = cellText(value);
        const libre = texto === 'LIBRE';
        pdf.setFont('helvetica', 'bold');
        pdf.setFontSize(libre ? 9 : 16);
        pdf.text(texto, x + cell / 2, top + cell / 2 + (libre ? 1.5 : 2.5), { align: 'center' });
      });
    });
  });

  pdf.save(archivo);
};

// ---------------------------------------------------------------- precios
// Misma regla que el backend (domain/pricing.py): la combinación más barata de las
// promociones activas y tablas sueltas. La tarifa la fija el administrador.

export interface Paquete {
  tablas: number;
  precio: number;
  nombre?: string;
}

export interface Tarifa {
  precio_unitario: number;
  paquetes: Paquete[];
}

/** Tarifa con que nació el sistema; se usa hasta que llega la del servidor. */
export const TARIFA_ORIGINAL: Tarifa = {
  precio_unitario: 3,
  paquetes: [
    { tablas: 5, precio: 10 },
    { tablas: 2, precio: 5 },
  ],
};

/** Paquetes que se aplican: "{tablas}x{precio}" → cantidad (ej. {"5x10": 1, "1x3": 1}). */
export const desglose = (numTablas: number, tarifa: Tarifa): Record<string, number> => {
  const n = Math.max(0, Math.floor(numTablas));
  const unidad: Paquete = { tablas: 1, precio: tarifa.precio_unitario };
  const opciones = [...tarifa.paquetes.filter((p) => p.tablas > 1), unidad].sort(
    (a, b) => b.tablas - a.tablas || a.precio - b.precio,
  );
  const costo = new Array<number>(n + 1).fill(0);
  const eleccion = new Array<Paquete>(n + 1).fill(unidad);
  for (let i = 1; i <= n; i++) {
    costo[i] = costo[i - 1] + unidad.precio;
    for (const p of opciones) {
      if (p.tablas <= i && costo[i - p.tablas] + p.precio < costo[i]) {
        costo[i] = costo[i - p.tablas] + p.precio;
        eleccion[i] = p;
      }
    }
  }
  const out: Record<string, number> = {};
  for (let i = n; i > 0; i -= eleccion[i].tablas) {
    const key = `${eleccion[i].tablas}x${eleccion[i].precio}`;
    out[key] = (out[key] || 0) + 1;
  }
  return out;
};

export const leerClave = (key: string): { tablas: number; precio: number } => {
  const [tablas, precio] = key.split('x').map(Number);
  return { tablas, precio };
};

/** Total a pagar por la cantidad de tablas con la tarifa dada. */
export const calcularTotal = (numTablas: number, tarifa: Tarifa): number =>
  Object.entries(desglose(numTablas, tarifa)).reduce(
    (acc, [k, n]) => acc + leerClave(k).precio * n,
    0,
  );

/** Lo que se cobra al agregar tablas: la diferencia, sin pasar del precio de las nuevas solas. */
export const cobroAdicional = (
  pagado: number,
  antes: number,
  nuevas: number,
  tarifa: Tarifa,
): number =>
  Math.max(
    0,
    Math.min(calcularTotal(antes + nuevas, tarifa) - pagado, calcularTotal(nuevas, tarifa)),
  );

/** Nombre de un paquete del desglose: "5 por $10" o "Tabla suelta ($3)". */
export const nombrePaquete = (key: string): string => {
  const { tablas, precio } = leerClave(key);
  return tablas === 1 ? `Tabla suelta ($${precio})` : `${tablas} por $${precio}`;
};

/** Texto como "1 × (5 por $10) + 1 × (2 por $5)"; vacío si no hay tablas. */
export const textoPromociones = (numTablas: number, tarifa: Tarifa): string =>
  Object.entries(desglose(numTablas, tarifa))
    .sort(([a], [b]) => leerClave(b).tablas - leerClave(a).tablas)
    .map(([k, n]) => {
      const { tablas, precio } = leerClave(k);
      return `${n} × (${tablas} por $${precio})`;
    })
    .join(' + ');
