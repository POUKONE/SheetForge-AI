/** Choices already made for the demo workbook, so that it shows a complete app. The visitor can change them all. */
export const DEMO_FILE="SheetForge_Demo_Magasins.xlsx";
export const DEMO_TITLE="Mes magasins";
export const DEMO_ABOUT="Ventes et stocks de cinq boutiques de décoration. Données fictives.";
type Choice={measure:string;group:string;agg:"sum"|"count";editable:boolean};
export const DEMO_MODULES:Record<string,Choice>={
  Ventes:{measure:"Montant",group:"Code_Magasin",agg:"sum",editable:false},
  Stocks:{measure:"",group:"Statut",agg:"count",editable:true},
  Produits:{measure:"",group:"Categorie",agg:"count",editable:false},
  Magasins:{measure:"",group:"Region",agg:"count",editable:false},
};
