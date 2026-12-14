// Tarifa vigente (precio de la tabla suelta y promociones activas) que fija el administrador.
import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { TARIFA_ORIGINAL, Tarifa } from './tablas';

@Injectable({ providedIn: 'root' })
export class TarifaService {
  private readonly http = inject(HttpClient);
  private readonly _tarifa = signal<Tarifa>(TARIFA_ORIGINAL);
  readonly tarifa = this._tarifa.asReadonly();

  /** Se pide cada vez que se abre una pantalla de venta (el admin puede haberla cambiado). */
  async cargar(): Promise<void> {
    try {
      const t = await firstValueFrom(this.http.get<Tarifa>('/api/promociones/tarifa'));
      this._tarifa.set({ precio_unitario: t.precio_unitario, paquetes: t.paquetes || [] });
    } catch {
      // Sin conexión se muestra la última conocida; el servidor cobra con la vigente.
    }
  }
}
