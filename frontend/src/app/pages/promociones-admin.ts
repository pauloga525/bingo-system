// Administración de las promociones de compra (solo admin): crear, editar, eliminar,
// un switch por promoción y un switch general que apaga todas a la vez. La tabla suelta
// tiene un precio base que siempre aplica. Los cambios valen para las ventas nuevas;
// las ya hechas conservan su precio.
import { HttpClient } from '@angular/common/http';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { Edit, LucideAngularModule, Plus, Save, Trash2, X } from 'lucide-angular';
import { firstValueFrom } from 'rxjs';

import { errorMessage } from '../core/http';
import { calcularTotal, textoPromociones } from '../core/tablas';

interface Promocion {
  _id: string;
  nombre: string;
  tablas: number;
  precio: number;
  activa: boolean;
}

interface Estado {
  activas: boolean;
  precio_unitario: number;
  promociones: Promocion[];
}

interface Borrador {
  _id?: string;
  nombre: string;
  tablas: number | null;
  precio: number | null;
}

const INPUT =
  'border border-gray-300 dark:border-gray-600 dark:bg-gray-700 dark:text-white rounded-lg px-3 py-2';
const SWITCH =
  'relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors disabled:opacity-60';
const KNOB = 'inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform';

@Component({
  selector: 'app-promociones-admin',
  imports: [LucideAngularModule],
  template: `
    <div class="p-6 lg:p-10 max-w-4xl">
      <h1 class="text-3xl font-bold text-gray-900 dark:text-white mb-2">Promociones de compra</h1>
      <p class="text-gray-600 dark:text-gray-300 mb-6">
        Al vender se cobra siempre la combinación más barata de las promociones encendidas y tablas
        sueltas. Los cambios valen para las ventas nuevas; las ya hechas conservan su precio.
      </p>

      @if (estado(); as e) {
        <!-- Switch general -->
        <div
          class="mb-4 rounded-xl border p-4 flex flex-wrap items-center justify-between gap-3"
          [class]="
            e.activas
              ? 'border-gray-200 bg-white dark:border-gray-700 dark:bg-gray-800'
              : 'border-red-300 bg-red-50 dark:border-red-800 dark:bg-red-900/20'
          "
        >
          <div>
            <h2 class="font-semibold text-gray-900 dark:text-white">Todas las promociones</h2>
            <p class="text-sm text-gray-600 dark:text-gray-300">
              @if (e.activas) {
                Encendidas: se aplican las promociones que tengan su switch activo.
              } @else {
                Apagadas: todas las tablas se cobran sueltas a \${{ e.precio_unitario }}. Al
                encenderlas vuelve a regir el switch de cada una.
              }
            </p>
          </div>
          <label class="flex items-center gap-3 cursor-pointer select-none">
            <span class="text-sm font-medium text-gray-700 dark:text-gray-200">
              {{ e.activas ? 'Promociones activas' : 'Promociones apagadas' }}
            </span>
            <button
              type="button"
              role="switch"
              [attr.aria-checked]="e.activas"
              aria-label="Activar o desactivar todas las promociones"
              (click)="cambiarGeneral()"
              [disabled]="ocupado()"
              [class]="switchCls + (e.activas ? ' bg-green-600' : ' bg-gray-300 dark:bg-gray-600')"
            >
              <span [class]="knobCls + (e.activas ? ' translate-x-5' : ' translate-x-0.5')"></span>
            </button>
          </label>
        </div>

        <!-- Precio de la tabla suelta -->
        <form
          (submit)="guardarUnitario($event)"
          class="mb-6 rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4 flex flex-wrap items-end gap-3"
        >
          <label class="flex flex-col gap-1">
            <span class="text-sm font-medium text-gray-700 dark:text-gray-200"
              >Precio de la tabla suelta ($)</span
            >
            <input
              type="number"
              min="1"
              [value]="unitario()"
              (input)="unitario.set(+$any($event.target).value || 0)"
              [class]="inputCls + ' w-32'"
            />
          </label>
          <button
            type="submit"
            [disabled]="ocupado() || unitario() === e.precio_unitario || unitario() < 1"
            class="flex items-center gap-2 bg-blue-600 text-white px-4 py-2 rounded-lg font-semibold hover:bg-blue-700 disabled:opacity-50"
          >
            <lucide-icon [img]="SaveIcon" [size]="16" /> Guardar precio
          </button>
          <p class="text-xs text-gray-500 dark:text-gray-400 basis-full">
            Siempre se aplica: es el precio cuando no alcanza para ninguna promoción.
          </p>
        </form>

        <!-- Lista de promociones -->
        <div
          class="rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 overflow-hidden mb-6"
        >
          <div class="flex items-center justify-between p-4 border-b dark:border-gray-700">
            <h2 class="font-semibold text-gray-900 dark:text-white">
              Promociones ({{ e.promociones.length }})
            </h2>
            <button
              type="button"
              (click)="nueva()"
              class="flex items-center gap-2 bg-blue-600 text-white px-3 py-2 rounded-lg text-sm font-semibold hover:bg-blue-700"
            >
              <lucide-icon [img]="PlusIcon" [size]="16" /> Nueva promoción
            </button>
          </div>

          @if (borrador(); as b) {
            <form
              (submit)="guardar($event)"
              class="p-4 bg-blue-50 dark:bg-blue-900/20 border-b dark:border-gray-700 flex flex-wrap items-end gap-3"
            >
              <label class="flex flex-col gap-1">
                <span class="text-sm text-gray-700 dark:text-gray-200">Tablas</span>
                <input
                  type="number"
                  min="2"
                  [value]="b.tablas ?? ''"
                  (input)="editarBorrador({ tablas: +$any($event.target).value || null })"
                  [class]="inputCls + ' w-24'"
                  aria-label="Cantidad de tablas de la promoción"
                />
              </label>
              <label class="flex flex-col gap-1">
                <span class="text-sm text-gray-700 dark:text-gray-200">Precio ($)</span>
                <input
                  type="number"
                  min="1"
                  [value]="b.precio ?? ''"
                  (input)="editarBorrador({ precio: +$any($event.target).value || null })"
                  [class]="inputCls + ' w-24'"
                  aria-label="Precio de la promoción"
                />
              </label>
              <label class="flex flex-col gap-1 grow min-w-48">
                <span class="text-sm text-gray-700 dark:text-gray-200">Nombre (opcional)</span>
                <input
                  [value]="b.nombre"
                  (input)="editarBorrador({ nombre: $any($event.target).value })"
                  [placeholder]="nombreSugerido()"
                  maxlength="60"
                  [class]="inputCls"
                />
              </label>
              <div class="flex gap-2">
                <button
                  type="submit"
                  [disabled]="ocupado() || !b.tablas || !b.precio"
                  class="flex items-center gap-1 bg-blue-600 text-white px-3 py-2 rounded-lg font-semibold hover:bg-blue-700 disabled:opacity-50"
                >
                  <lucide-icon [img]="SaveIcon" [size]="16" /> {{ b._id ? 'Guardar' : 'Crear' }}
                </button>
                <button
                  type="button"
                  (click)="borrador.set(null)"
                  class="flex items-center gap-1 border px-3 py-2 rounded-lg dark:text-white hover:bg-gray-100 dark:hover:bg-gray-700"
                >
                  <lucide-icon [img]="XIcon" [size]="16" /> Cancelar
                </button>
              </div>
              @if (ahorro(); as a) {
                <p
                  class="text-xs basis-full"
                  [class]="a.ok ? 'text-green-700 dark:text-green-400' : 'text-red-600'"
                >
                  {{ a.texto }}
                </p>
              }
            </form>
          }

          <ul class="divide-y divide-gray-200 dark:divide-gray-700">
            @for (p of e.promociones; track p._id) {
              <li
                class="p-4 flex flex-wrap items-center gap-4"
                [class.opacity-60]="!e.activas || !p.activa"
              >
                <button
                  type="button"
                  role="switch"
                  [attr.aria-checked]="p.activa"
                  [attr.aria-label]="'Activar promoción ' + p.nombre"
                  (click)="cambiarActiva(p)"
                  [disabled]="ocupado()"
                  [class]="
                    switchCls + (p.activa ? ' bg-green-600' : ' bg-gray-300 dark:bg-gray-600')
                  "
                >
                  <span
                    [class]="knobCls + (p.activa ? ' translate-x-5' : ' translate-x-0.5')"
                  ></span>
                </button>
                <div class="grow">
                  <p class="font-semibold text-gray-900 dark:text-white">{{ p.nombre }}</p>
                  <p class="text-sm text-gray-600 dark:text-gray-400">
                    {{ p.tablas }} tablas por \${{ p.precio }} · ahorra \${{
                      p.tablas * e.precio_unitario - p.precio
                    }}
                    @if (!p.activa) {
                      · <span class="text-gray-500">apagada</span>
                    } @else if (!e.activas) {
                      · <span class="text-red-600">apagada por el switch general</span>
                    }
                  </p>
                </div>
                <button
                  type="button"
                  (click)="editar(p)"
                  class="text-blue-600 hover:text-blue-800 p-1"
                  [attr.aria-label]="'Editar ' + p.nombre"
                  title="Editar"
                >
                  <lucide-icon [img]="EditIcon" [size]="18" />
                </button>
                <button
                  type="button"
                  (click)="eliminar(p)"
                  class="text-red-600 hover:text-red-800 p-1"
                  [attr.aria-label]="'Eliminar ' + p.nombre"
                  title="Eliminar"
                >
                  <lucide-icon [img]="TrashIcon" [size]="18" />
                </button>
              </li>
            } @empty {
              <li class="p-6 text-center text-gray-500">
                No hay promociones: todas las tablas se cobran sueltas.
              </li>
            }
          </ul>
        </div>

        <!-- Simulador -->
        <div
          class="rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-4"
        >
          <h2 class="font-semibold text-gray-900 dark:text-white mb-2">¿Cuánto se cobra?</h2>
          <div class="flex flex-wrap items-center gap-3">
            <input
              type="number"
              min="1"
              [value]="simular()"
              (input)="simular.set(+$any($event.target).value || 0)"
              [class]="inputCls + ' w-24'"
              aria-label="Cantidad de tablas a simular"
            />
            <span class="text-gray-700 dark:text-gray-200">tablas →</span>
            <strong class="text-lg text-blue-600">\${{ simulado().total }}</strong>
            <span class="text-sm text-gray-500 dark:text-gray-400">{{ simulado().texto }}</span>
          </div>
        </div>
      } @else {
        <p class="text-gray-500">{{ error() || 'Cargando...' }}</p>
      }
    </div>
  `,
})
export class PromocionesAdmin implements OnInit {
  private readonly http = inject(HttpClient);
  protected readonly PlusIcon = Plus;
  protected readonly EditIcon = Edit;
  protected readonly TrashIcon = Trash2;
  protected readonly SaveIcon = Save;
  protected readonly XIcon = X;
  protected readonly inputCls = INPUT;
  protected readonly switchCls = SWITCH;
  protected readonly knobCls = KNOB;

  protected readonly estado = signal<Estado | null>(null);
  protected readonly error = signal('');
  protected readonly ocupado = signal(false);
  protected readonly unitario = signal(3);
  protected readonly borrador = signal<Borrador | null>(null);
  protected readonly simular = signal(7);

  /** Tarifa que se cobra hoy (como la calcula el servidor). */
  private readonly tarifa = computed(() => {
    const e = this.estado();
    return {
      precio_unitario: e?.precio_unitario || 3,
      paquetes: e?.activas ? e.promociones.filter((p) => p.activa) : [],
    };
  });
  protected readonly simulado = computed(() => ({
    total: calcularTotal(this.simular(), this.tarifa()),
    texto: textoPromociones(this.simular(), this.tarifa()),
  }));
  protected readonly nombreSugerido = computed(() => {
    const b = this.borrador();
    return b?.tablas && b.precio ? `${b.tablas} por $${b.precio}` : 'Ej.: 5 por $10';
  });
  protected readonly ahorro = computed(() => {
    const b = this.borrador();
    const unit = this.estado()?.precio_unitario || 3;
    if (!b?.tablas || !b.precio) return null;
    const sueltas = b.tablas * unit;
    if (b.tablas < 2) return { ok: false, texto: 'Una promoción debe tener al menos 2 tablas.' };
    return b.precio < sueltas
      ? {
          ok: true,
          texto: `Sueltas costarían $${sueltas}: el comprador ahorra $${sueltas - b.precio}.`,
        }
      : {
          ok: false,
          texto: `No es promoción: ${b.tablas} tablas sueltas cuestan $${sueltas}. El precio debe ser menor.`,
        };
  });

  async ngOnInit(): Promise<void> {
    try {
      this.aplicar(await firstValueFrom(this.http.get<Estado>('/api/promociones')));
    } catch (err) {
      this.error.set(errorMessage(err, 'No se pudieron cargar las promociones.'));
    }
  }

  private aplicar(e: Estado): void {
    this.estado.set({
      activas: e.activas,
      precio_unitario: e.precio_unitario,
      promociones: e.promociones,
    });
    this.unitario.set(e.precio_unitario);
  }

  /** Ejecuta un cambio y refresca el estado con la respuesta del servidor. */
  private async enviar(peticion: Promise<Estado>, fallo: string): Promise<boolean> {
    this.ocupado.set(true);
    try {
      this.aplicar(await peticion);
      return true;
    } catch (err) {
      alert(errorMessage(err, fallo));
      return false;
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async cambiarGeneral(): Promise<void> {
    const e = this.estado();
    if (!e) return;
    const pregunta = e.activas
      ? `¿Apagar TODAS las promociones?\n\nLas ventas nuevas se cobrarán sueltas a $${e.precio_unitario} cada tabla. Las ventas ya hechas no cambian.`
      : '¿Encender de nuevo las promociones? Se aplicarán las que tengan su switch activo.';
    if (!confirm(pregunta)) return;
    await this.enviar(
      firstValueFrom(this.http.put<Estado>('/api/promociones/config', { activas: !e.activas })),
      'No se pudo cambiar el switch general.',
    );
  }

  protected async guardarUnitario(event: Event): Promise<void> {
    event.preventDefault();
    if (!confirm(`¿Cobrar la tabla suelta a $${this.unitario()} en las ventas nuevas?`)) return;
    const ok = await this.enviar(
      firstValueFrom(
        this.http.put<Estado>('/api/promociones/config', { precio_unitario: this.unitario() }),
      ),
      'No se pudo guardar el precio.',
    );
    if (!ok) this.unitario.set(this.estado()?.precio_unitario || 3);
  }

  protected async cambiarActiva(p: Promocion): Promise<void> {
    await this.enviar(
      firstValueFrom(this.http.put<Estado>(`/api/promociones/${p._id}`, { activa: !p.activa })),
      'No se pudo cambiar la promoción.',
    );
  }

  protected nueva(): void {
    this.borrador.set({ nombre: '', tablas: null, precio: null });
  }

  protected editar(p: Promocion): void {
    const automatico = p.nombre === `${p.tablas} por $${p.precio}`;
    this.borrador.set({
      _id: p._id,
      nombre: automatico ? '' : p.nombre,
      tablas: p.tablas,
      precio: p.precio,
    });
  }

  protected editarBorrador(cambio: Partial<Borrador>): void {
    this.borrador.update((b) => (b ? { ...b, ...cambio } : b));
  }

  protected async guardar(event: Event): Promise<void> {
    event.preventDefault();
    const b = this.borrador();
    if (!b) return;
    const body = { tablas: b.tablas, precio: b.precio, nombre: b.nombre.trim() };
    const peticion = b._id
      ? firstValueFrom(this.http.put<Estado>(`/api/promociones/${b._id}`, body))
      : firstValueFrom(this.http.post<Estado>('/api/promociones', body));
    if (await this.enviar(peticion, 'No se pudo guardar la promoción.')) this.borrador.set(null);
  }

  protected async eliminar(p: Promocion): Promise<void> {
    if (
      !confirm(`¿Eliminar la promoción "${p.nombre}"?\n\nLas ventas ya hechas conservan su precio.`)
    )
      return;
    await this.enviar(
      firstValueFrom(this.http.delete<Estado>(`/api/promociones/${p._id}`)),
      'No se pudo eliminar la promoción.',
    );
  }
}
