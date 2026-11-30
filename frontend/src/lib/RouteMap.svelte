<!--
  Leaflet-kort over Beijing med vejnettet (blå), origin-pin (A), destination-pin (B)
  og den beregnede rute (orange, stiplet).

  Komponenten bestemmer ikke selv, hvor pins står: den får positionerne som props og
  melder klik og træk tilbage til App.svelte, som snapper dem til vejnettet.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import L from 'leaflet';
  import 'leaflet/dist/leaflet.css';
  import type { Coordinate, Road } from './api';

  type Which = 'origin' | 'destination';

  type Props = {
    roads: Road[];
    origin: Coordinate | null;
    destination: Coordinate | null;
    route: Coordinate[];
    /** Brugeren klikkede et sted på kortet. */
    onclick: (at: Coordinate) => void;
    /** Brugeren trak en pin og slap den. */
    onmove: (which: Which, at: Coordinate) => void;
  };

  let { roads, origin, destination, route, onclick, onmove }: Props = $props();

  let container: HTMLDivElement;
  let map = $state<L.Map>();

  const roadLayer = L.layerGroup();
  const routeLayer = L.layerGroup();
  const markers = {
    origin: createPin('origin', 'A'),
    destination: createPin('destination', 'B'),
  };

  const toLatLng = (c: Coordinate) => L.latLng(c.lat, c.lon);
  const fromLatLng = (p: L.LatLng): Coordinate => ({ lat: p.lat, lon: p.lng });

  function createPin(which: Which, label: string) {
    const marker = L.marker([0, 0], {
      draggable: true,
      keyboard: false,
      icon: L.divIcon({ className: `pin pin-${which}`, html: label, iconSize: [28, 28], iconAnchor: [14, 14] }),
    });
    marker.on('dragend', () => onmove(which, fromLatLng(marker.getLatLng())));
    return marker;
  }

  function showPin(marker: L.Marker, at: Coordinate | null) {
    if (!map) return;
    if (at) {
      marker.setLatLng(toLatLng(at));
      if (!map.hasLayer(marker)) marker.addTo(map);
    } else {
      marker.remove();
    }
  }

  onMount(() => {
    const m = L.map(container).setView([39.93, 116.4], 11);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap contributors',
    }).addTo(m);
    roadLayer.addTo(m);
    routeLayer.addTo(m);
    m.on('click', (e) => onclick(fromLatLng(e.latlng)));
    map = m;

    return () => m.remove();
  });

  // Hver $effect kører igen, når de props den læser ændrer sig
  $effect(() => {
    if (!map) return;
    roadLayer.clearLayers();
    for (const road of roads) {
      L.polyline(road.points.map(toLatLng), { color: '#4a6cf7', weight: 4, opacity: 0.85 })
        .bindTooltip(road.name, { sticky: true })
        .addTo(roadLayer);
    }
  });

  $effect(() => showPin(markers.origin, origin));
  $effect(() => showPin(markers.destination, destination));

  $effect(() => {
    if (!map) return;
    routeLayer.clearLayers();
    if (route.length > 1) {
      L.polyline(route.map(toLatLng), { color: '#e8590c', weight: 5, dashArray: '8 8' }).addTo(routeLayer);
    }
  });
</script>

<div class="map" bind:this={container}></div>

<style>
  .map {
    width: 100%;
    height: 100%;
    min-height: 400px;
  }

  /* Leaflet laver pin-elementerne selv, uden for Svelte, så stilen skal være :global */
  :global(.pin) {
    display: grid;
    place-items: center;
    border-radius: 50%;
    border: 2px solid white;
    box-shadow: 0 1px 4px rgb(0 0 0 / 0.4);
    color: white;
    font: bold 14px system-ui, sans-serif;
    cursor: grab;
  }
  :global(.pin-origin) { background: #2b8a3e; }
  :global(.pin-destination) { background: #c92a2a; }
</style>
