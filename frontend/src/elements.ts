/** Static periodic table data. The order is that of the atomic number. */

const DATA =
  "H Hydrogen,He Helium,Li Lithium,Be Beryllium,B Boron,C Carbon,N Nitrogen,O Oxygen,F Fluorine," +
  "Ne Neon,Na Sodium,Mg Magnesium,Al Aluminium,Si Silicon,P Phosphorus,S Sulfur,Cl Chlorine,Ar Argon," +
  "K Potassium,Ca Calcium,Sc Scandium,Ti Titanium,V Vanadium,Cr Chromium,Mn Manganese,Fe Iron,Co Cobalt," +
  "Ni Nickel,Cu Copper,Zn Zinc,Ga Gallium,Ge Germanium,As Arsenic,Se Selenium,Br Bromine,Kr Krypton," +
  "Rb Rubidium,Sr Strontium,Y Yttrium,Zr Zirconium,Nb Niobium,Mo Molybdenum,Tc Technetium,Ru Ruthenium," +
  "Rh Rhodium,Pd Palladium,Ag Silver,Cd Cadmium,In Indium,Sn Tin,Sb Antimony,Te Tellurium,I Iodine," +
  "Xe Xenon,Cs Caesium,Ba Barium,La Lanthanum,Ce Cerium,Pr Praseodymium,Nd Neodymium,Pm Promethium," +
  "Sm Samarium,Eu Europium,Gd Gadolinium,Tb Terbium,Dy Dysprosium,Ho Holmium,Er Erbium,Tm Thulium," +
  "Yb Ytterbium,Lu Lutetium,Hf Hafnium,Ta Tantalum,W Tungsten,Re Rhenium,Os Osmium,Ir Iridium," +
  "Pt Platinum,Au Gold,Hg Mercury,Tl Thallium,Pb Lead,Bi Bismuth,Po Polonium,At Astatine,Rn Radon," +
  "Fr Francium,Ra Radium,Ac Actinium,Th Thorium,Pa Protactinium,U Uranium,Np Neptunium,Pu Plutonium," +
  "Am Americium,Cm Curium,Bk Berkelium,Cf Californium,Es Einsteinium,Fm Fermium,Md Mendelevium," +
  "No Nobelium,Lr Lawrencium,Rf Rutherfordium,Db Dubnium,Sg Seaborgium,Bh Bohrium,Hs Hassium," +
  "Mt Meitnerium,Ds Darmstadtium,Rg Roentgenium,Cn Copernicium,Nh Nihonium,Fl Flerovium,Mc Moscovium," +
  "Lv Livermorium,Ts Tennessine,Og Oganesson";

export interface ElementData {
  /** As pycalphad writes it (uppercase). */
  key: string;
  symbol: string;
  name: string;
  z: number;
  row: number;
  column: number;
}

/** Position (row, column) in the 18-column grid; rows 9 and 10 are the f series. */
function position(z: number): [number, number] {
  if (z === 1) return [1, 1];
  if (z === 2) return [1, 18];
  if (z <= 18) {
    const offset = (z - 3) % 8;
    return [z <= 10 ? 2 : 3, offset < 2 ? offset + 1 : offset + 11];
  }
  if (z <= 54) return [z <= 36 ? 4 : 5, ((z - 19) % 18) + 1];
  const start = z <= 86 ? 55 : 87;
  const row = z <= 86 ? 6 : 7;
  const offset = z - start;
  if (offset < 2) return [row, offset + 1];
  if (offset < 17) return [row + 3, offset + 2]; // La-Lu and Ac-Lr
  return [row, offset - 13];
}

export const ELEMENTS: ElementData[] = DATA.split(",").map((entry, index) => {
  const [symbol, name] = entry.split(" ");
  const [row, column] = position(index + 1);
  return { key: symbol.toUpperCase(), symbol, name, z: index + 1, row, column };
});

const BY_KEY = new Map(ELEMENTS.map((element) => [element.key, element]));

export const elementData = (key: string) => BY_KEY.get(key);

export const displaySymbol = (key: string) => BY_KEY.get(key)?.symbol ?? key;
