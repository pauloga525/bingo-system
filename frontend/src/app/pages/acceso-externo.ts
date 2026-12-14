// Acceso del público general (externo): cédula + correo de la compra → sus tablas.
// Los dos datos deben coincidir con una compra; el backend limita los intentos fallidos.
import { HttpClient } from '@angular/common/http';
import { Component, inject, output, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { errorMessage } from '../core/http';
import { SesionResponse } from '../core/session';

const INPUT =
  'w-full p-3 rounded-lg bg-gray-900 border border-gray-700 text-white placeholder-gray-500';

@Component({
  selector: 'app-acceso-externo',
  template: `
    <div class="space-y-4">
      <p class="text-sm text-gray-400">
        Escribe la cédula y el correo que diste al comprar tus tablas para verlas.
      </p>
      <form (submit)="ingresar($event)" class="space-y-3">
        <input
          [value]="cedula()"
          (input)="cedula.set($any($event.target).value.trim())"
          inputmode="numeric"
          autocomplete="off"
          placeholder="Cédula"
          aria-label="Cédula"
          [class]="input"
        />
        <input
          type="email"
          [value]="correo()"
          (input)="correo.set($any($event.target).value.trim())"
          autocomplete="email"
          placeholder="Correo"
          aria-label="Correo"
          [class]="input"
        />
        <button
          type="submit"
          [disabled]="ocupado() || !cedula() || !correo()"
          class="w-full bg-yellow-500 hover:bg-yellow-400 text-gray-900 font-bold py-3 rounded-lg disabled:opacity-50"
        >
          {{ ocupado() ? 'Ingresando...' : 'Ver mis tablas' }}
        </button>
      </form>
      @if (error()) {
        <div
          class="bg-red-500/20 border border-red-500 text-red-300 p-3 rounded-lg text-sm"
          role="alert"
        >
          {{ error() }}
        </div>
      }
    </div>
  `,
})
export class AccesoExterno {
  private readonly http = inject(HttpClient);
  readonly entrar = output<SesionResponse>();
  protected readonly input = INPUT;

  protected readonly cedula = signal('');
  protected readonly correo = signal('');
  protected readonly error = signal('');
  protected readonly ocupado = signal(false);

  protected async ingresar(event: Event): Promise<void> {
    event.preventDefault();
    if (this.ocupado()) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.entrar.emit(
        await firstValueFrom(
          this.http.post<SesionResponse>('/api/auth/externo/ingresar', {
            cedula: this.cedula(),
            correo: this.correo(),
          }),
        ),
      );
    } catch (err) {
      this.error.set(errorMessage(err, 'No se pudo ingresar. Intenta nuevamente.'));
    } finally {
      this.ocupado.set(false);
    }
  }
}
