// Agregar cartones (tablas) a un participante existente.
import { HttpClient } from '@angular/common/http';
import { Component, OnInit, computed, inject, input, signal } from '@angular/core';
import { Router } from '@angular/router';
import { ArrowLeft, LucideAngularModule, Save } from 'lucide-angular';
import { firstValueFrom } from 'rxjs';

import { errorMessage, isConflict } from '../core/http';
import { conMensaje } from '../core/loading';
import { Cargo, SessionService } from '../core/session';
import { calcularTotal, cobroAdicional, textoPromociones } from '../core/tablas';
import { TarifaService } from '../core/tarifa';
import { RolVenta } from '../shared/rol-venta';
import { VentaParticipante } from './add-user';

@Component({
  selector: 'app-add-carton',
  imports: [LucideAngularModule, RolVenta],
  template: `
    <div class="p-6 lg:p-10">
      <button
        type="button"
        (click)="volver()"
        class="flex items-center gap-2 text-gray-600 hover:text-gray-900 mb-8"
      >
        <lucide-icon [img]="ArrowLeftIcon" [size]="20" /> Volver
      </button>

      <div class="max-w-lg mx-auto">
        <h1 class="text-3xl font-bold text-gray-900 dark:text-white mb-2">
          Añadir Cartones de Bingo
        </h1>
        <p class="text-gray-600 dark:text-gray-300 mb-8">
          Indique cuántas tablas más compra el participante.
        </p>

        <form (submit)="enviar($event)" class="bg-white dark:bg-gray-900 rounded-lg p-6 border">
          <p class="text-sm text-gray-600 dark:text-gray-400 mb-4">
            Las tablas se entregan en orden: al guardar se asignan las siguientes disponibles de la
            cola.
          </p>
          <div class="mb-4">
            <app-rol-venta [(rol)]="rolVenta" [permitidos]="permitidos()" />
          </div>
          <label class="block text-gray-700 dark:text-gray-300 mb-2" for="cantidad"
            >Cantidad de tablas a añadir</label
          >
          <input
            id="cantidad"
            type="number"
            min="1"
            [value]="cantidad()"
            (input)="cantidad.set(+$any($event.target).value || 0)"
            class="w-full p-3 border border-gray-300 dark:border-gray-600 rounded-lg dark:bg-gray-800 dark:text-white"
          />
          <div class="mt-6 text-right">
            <p class="text-lg font-semibold text-gray-800 dark:text-gray-100">
              Total a pagar: <span class="text-blue-600">\${{ total() }}</span>
            </p>
            <!-- La promoción se calcula sobre todas las tablas del participante. -->
            <p class="text-sm text-gray-500 dark:text-gray-400">
              Ya tiene {{ actuales() }} tabla(s) (\${{ pagadoAntes() }}). Con estas quedan
              {{ actuales() + cantidad() }} → \${{ totalNuevo() }}
              @if (promociones()) {
                ({{ promociones() }})
              }
            </p>
          </div>
          <div class="mt-8 flex justify-end gap-4">
            <button
              type="button"
              (click)="volver()"
              class="px-4 py-2.5 border rounded-lg font-bold hover:bg-gray-100 dark:text-white"
            >
              Cancelar
            </button>
            <button
              type="submit"
              [disabled]="loading()"
              class="flex items-center gap-2 bg-blue-600 text-white px-4 py-2.5 rounded-lg font-bold hover:bg-blue-700 disabled:opacity-60"
            >
              <lucide-icon [img]="SaveIcon" [size]="16" />
              {{ loading() ? 'Guardando...' : 'Guardar Cartones' }}
            </button>
          </div>
        </form>
      </div>
    </div>
  `,
})
export class AddCarton implements OnInit {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);
  private readonly session = inject(SessionService);
  private readonly tarifas = inject(TarifaService);
  protected readonly ArrowLeftIcon = ArrowLeft;
  protected readonly SaveIcon = Save;

  /** Parámetro de ruta :userId (id del participante). */
  readonly userId = input.required<string>();

  /** Tablas a añadir; se toman de la cola al guardar. */
  protected readonly cantidad = signal(1);
  protected readonly loading = signal(false);
  /** Tablas que el participante ya tiene (la promoción cuenta todas). */
  protected readonly actuales = signal(0);
  protected readonly rolVenta = signal('');
  /** Si no le vendió antes (alumno de otro curso), solo puede usar sus roles sin curso. */
  protected readonly permitidos = signal<Cargo[] | null>(null);
  /** Lo que ya pagó (total_pagar del servidor; los antiguos sin él, con la tarifa vigente). */
  private readonly pagado = signal<number | null>(null);
  protected readonly pagadoAntes = computed(
    () => this.pagado() ?? calcularTotal(this.actuales(), this.tarifas.tarifa()),
  );
  /** Lo que se cobra ahora: la diferencia, igual que el servidor. */
  protected readonly total = computed(() =>
    cobroAdicional(this.pagadoAntes(), this.actuales(), this.cantidad(), this.tarifas.tarifa()),
  );
  protected readonly totalNuevo = computed(() => this.pagadoAntes() + this.total());
  protected readonly promociones = computed(() =>
    textoPromociones(this.actuales() + this.cantidad(), this.tarifas.tarifa()),
  );

  async ngOnInit(): Promise<void> {
    void this.tarifas.cargar();
    try {
      const resp = await firstValueFrom(
        this.http.get<{
          participante?: { tablas?: unknown[]; ventas?: VentaParticipante[]; total_pagar?: number };
        }>(`/api/participante/${this.userId()}`),
      );
      const p = resp.participante;
      this.actuales.set(p?.tablas?.length || 0);
      this.pagado.set(typeof p?.total_pagar === 'number' ? p.total_pagar : null);
      const id = this.session.user()?.id;
      const propio = (p?.ventas || []).some((v) => v.vendedor === id);
      this.permitidos.set(
        propio || this.session.isAdmin()
          ? null
          : this.session.cargosVenta().filter((c) => c !== 'animador'),
      );
    } catch {
      this.actuales.set(0);
    }
  }

  protected volver(): void {
    void this.router.navigate(['/admin/user', this.userId(), 'cartones']);
  }

  protected async enviar(event: Event): Promise<void> {
    event.preventDefault();
    if (this.loading()) return; // ignora clics repetidos mientras se guarda
    const cantidad = this.cantidad();
    if (cantidad <= 0) {
      alert('Indique cuántas tablas añadir');
      return;
    }
    const user = this.session.user();
    this.loading.set(true);
    try {
      const resp = await firstValueFrom(
        this.http.post<{ success: boolean; message?: string; seriales?: string[] }>(
          `/api/participante/${this.userId()}/tablas/${user?.tipo_usuario}`,
          { cantidad, usuario_id: user?.id, rol_venta: this.rolVenta() || undefined },
          { context: conMensaje('Agregando tablas...') },
        ),
      );
      if (resp.success) {
        alert(
          `Tablas agregadas: ${(resp.seriales || []).join(', ')}\nCobrar: $${this.total()}\n` +
            'Se envía por correo la lista actualizada de tablas.',
        );
        this.volver();
      } else {
        alert(resp.message || 'Error al agregar tablas');
      }
    } catch (err) {
      alert(errorMessage(err, 'Error al agregar tablas'));
      // 409: otra venta se llevó las tablas; se vuelve a leer lo que tiene el participante.
      if (isConflict(err)) await this.ngOnInit();
    } finally {
      this.loading.set(false);
    }
  }
}
