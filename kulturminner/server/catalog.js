'use strict';

// The collections of api.ra.no this app exposes. `dataset` and `collection`
// are the path segments upstream: /<dataset>/collections/<collection>.
const CATALOG = [
  {
    key: 'kulturminner',
    dataset: 'kulturminner',
    collection: 'kulturminner',
    title: 'Heritage sites',
    localTitle: 'Kulturminner',
    description:
      'Every heritage site in mainland Norway and Svalbard registered in Askeladden, whatever its protection status.',
  },
  {
    key: 'lokaliteter',
    dataset: 'LokaliteterEnkeltminnerOgSikringssoner',
    collection: 'lokaliteter',
    title: 'Localities',
    localTitle: 'Lokaliteter',
    description: 'Heritage localities: delimited areas that hold one or more individual monuments.',
  },
  {
    key: 'enkeltminner',
    dataset: 'LokaliteterEnkeltminnerOgSikringssoner',
    collection: 'enkeltminner',
    title: 'Individual monuments',
    localTitle: 'Enkeltminner',
    description: 'The individual monuments inside localities, such as a single grave mound or building.',
  },
  {
    key: 'sikringssoner',
    dataset: 'kulturminner',
    collection: 'sikringssoner',
    title: 'Safety zones',
    localTitle: 'Sikringssoner',
    description: 'The protective zone around automatically protected sites (Cultural Heritage Act §6).',
  },
  {
    key: 'fredabygninger',
    dataset: 'KulturminnerFredaBygninger',
    collection: 'fredabygninger',
    title: 'Protected buildings',
    localTitle: 'Freda bygninger',
    description: 'Buildings protected by law, with dating, materials, function and dimensions.',
  },
  {
    key: 'sefrak',
    dataset: 'KulturminnerSEFRAKbygninger',
    collection: 'sefrakbygninger',
    title: 'SEFRAK buildings',
    localTitle: 'SEFRAK-bygninger',
    description: 'The SEFRAK register of buildings from before 1900 (before 1945 in Finnmark).',
  },
  {
    key: 'kulturmiljoer',
    dataset: 'kulturmiljoer',
    collection: 'kulturmiljoer',
    title: 'Cultural environments',
    localTitle: 'Kulturmiljøer',
    description: 'Protected cultural environments, world heritage and urban areas of national interest.',
  },
  {
    key: 'verdensarv',
    dataset: 'verdensarv',
    collection: 'verdensarvomrader',
    title: 'World Heritage areas',
    localTitle: 'Verdensarvområder',
    description: "Norway's areas on the UNESCO World Heritage List.",
  },
  {
    key: 'buffersoner',
    dataset: 'verdensarv',
    collection: 'buffersoner',
    title: 'World Heritage buffer zones',
    localTitle: 'Buffersoner',
    description: 'Buffer zones around the World Heritage areas.',
  },
  {
    key: 'tettetrehusmiljoer',
    dataset: 'brannvern',
    collection: 'tettetrehusmiljoer',
    title: 'Dense wooden-house districts',
    localTitle: 'Tette trehusmiljøer',
    description: 'Districts of closely built wooden houses, mapped for fire protection.',
  },
  {
    key: 'brannsmitteomrader',
    dataset: 'brannvern',
    collection: 'brannsmitteomrader',
    title: 'Fire-spread areas',
    localTitle: 'Brannsmitteområder',
    description: 'Areas where a fire can spread between buildings.',
  },
  {
    key: 'brukerminner',
    dataset: 'brukerminner',
    collection: 'brukerminner',
    title: 'User-contributed memories',
    localTitle: 'Brukerminner',
    description: 'Heritage entries added by the public on kulturminnesok.no, often with photos.',
  },
];

const BY_KEY = new Map(CATALOG.map((c) => [c.key, c]));

module.exports = { CATALOG, BY_KEY };
