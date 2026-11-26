<!--
  Mock-UI. Opret et Svelte-projekt og erstat src/App.svelte med denne fil:
    npm create vite@latest frontend -- --template svelte
    cd frontend && npm install && npm run dev
-->
<script>
  import { onMount } from 'svelte';

  const API = 'http://localhost:8000';

  let places = [];
  let origin = '';
  let destination = '';
  let departureTime = '2026-11-25T08:30';
  let result = null;
  let error = null;
  let loading = false;

  onMount(async () => {
    const res = await fetch(`${API}/places`);
    places = await res.json();
  });

  async function beregnRejsetid() {
    loading = true;
    error = null;
    result = null;
    try {
      const res = await fetch(`${API}/travel-time`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ origin, destination, departure_time: departureTime })
      });
      if (!res.ok) throw new Error(`Fejl ${res.status}: ${await res.text()}`);
      result = await res.json();
    } catch (e) {
      error = e.message;
    } finally {
      loading = false;
    }
  }
</script>

<main>
  <h1>Rejsetid i Beijing</h1>

  <label>Fra
    <select bind:value={origin}>
      <option value="" disabled>Vælg start</option>
      {#each places as p}<option value={p}>{p}</option>{/each}
    </select>
  </label>

  <label>Til
    <select bind:value={destination}>
      <option value="" disabled>Vælg destination</option>
      {#each places as p}<option value={p}>{p}</option>{/each}
    </select>
  </label>

  <label>Afgang
    <input type="datetime-local" bind:value={departureTime} />
  </label>

  <button on:click={beregnRejsetid} disabled={!origin || !destination || loading}>
    {loading ? 'Beregner...' : 'Udregn duration for rejsen'}
  </button>

  {#if error}<p class="error">{error}</p>{/if}

  {#if result}
    <p><strong>{Math.round(result.travel_time_seconds / 60)} min</strong>
      ({result.distance_km} km)</p>
  {/if}
</main>

<style>
  main { max-width: 400px; margin: 2rem auto; font-family: sans-serif; display: grid; gap: 0.8rem; }
  label { display: grid; gap: 0.2rem; }
  .error { color: crimson; }
</style>