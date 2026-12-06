import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('../assets/js/health-display.js',import.meta.url),'utf8');
const {healthKind}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const examples=[
  ['Calendario',null,'ok'],
  ['Porteros','Corresponde a otra jornada','review'],
  ['Porteros','Fecha no válida','review'],
  ['Porteros','SV% por peligro pendiente: falta verificar el detalle de disparos','partial'],
  ['Estadísticas avanzadas','Hay muestras incompletas','partial'],
  ['Estadísticas avanzadas','El corte incluye el partido analizado','review'],
  ['Equipos especiales','Hay ventanas PP/PK incompletas','partial'],
  ['Alineaciones y bajas','Fuentes por verificar (28 avisos)','partial'],
  ['Alineaciones y bajas','Más de 45 min sin renovar alguna alineación','review'],
  ['Rendimiento individual','Cobertura parcial: 1095 ventanas por situación y 0 ventanas de uso; valores incompletos con —','partial'],
  ['Rendimiento individual','Sin muestra convertido en cero','review'],
  ['Modelo predictivo','Validación pendiente · seguimiento experimental','monitor'],
  ['Modelo predictivo','Registro de otra jornada','review'],
  ['Marcador base','Marcador base · validación pendiente','monitor'],
  ['Props modeladas','Seguimiento ampliado con casos para revisar','monitor'],
  ['Props modeladas','Probabilidad individual publicada sin verificar','review'],
  ['Centro de decisiones','Centro de decisiones · validación pendiente','monitor'],
  ['Riesgo del modelo','Contexto de riesgo · efectos pendientes de cuantificar','monitor']
];
for(const [a,b,want] of examples)assert.equal(healthKind(a,b),want,`${a}: ${b}`);
console.log(`Vigencia NHL: ${examples.length} estados verificados.`);
