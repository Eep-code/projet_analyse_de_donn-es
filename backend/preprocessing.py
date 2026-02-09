import pandas as pd
import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler, MinMaxScaler, LabelEncoder, OneHotEncoder
from sklearn.feature_selection import SequentialFeatureSelector
from sklearn.linear_model import LinearRegression
from sklearn.decomposition import PCA
from sklearn.manifold import TSNE, LocallyLinearEmbedding
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error, r2_score
import os
import json

class PreprocessingPipeline:
    def __init__(self, input_path, output_path):
        self.input_path = input_path
        self.output_path = output_path
        self.df = None
        self.log = []
        self.model = None
        self.current_model_name = None
        self.features = []
        
        # État du workflow
        self.steps_completed = {
            "import": False,
            "cleaning": False,
            "selection": False,
            "transformation": False,
            "reduction": False,
            "modeling": False
        }

    def get_workflow_status(self):
        return self.steps_completed

    def reset_workflow(self):
        """Réinitialise tout le workflow"""
        self.steps_completed = {
            "import": False,
            "cleaning": False,
            "selection": False,
            "transformation": False,
            "reduction": False,
            "modeling": False
        }
        self.log = ["Workflow réinitialisé."]
        # On pourrait aussi supprimer le fichier output_path si on veut un reset physique
        if os.path.exists(self.output_path):
            try:
                # Optionnel: On ne le supprime pas forcément pour éviter les erreurs de lecture, 
                # mais on peut le vider ou laisser les étapes le réécrire.
                pass
            except Exception:
                pass
        return {"message": "Workflow réinitialisé avec succès", "status": self.steps_completed}

    def import_dataset(self):
        """Étape 1: Importation du dataset initial"""
        self.log = []
        if os.path.exists(self.input_path):
            self.df = pd.read_csv(self.input_path)
            self.steps_completed["import"] = True
            self.log.append(f"Dataset importé avec succès: {self.input_path}")
            
            # Tentative de projection rapide pour l'aperçu
            pca_data = self._get_quick_projection(self.df)
            if pca_data:
                self.log.append("Projection PCA générée pour l'aperçu initial.")

            # Statistiques descriptives pour les colonnes numériques
            summary_stats = None
            try:
                # On remplace les NaN par None pour le JSON
                summary_stats = self.df.describe().round(2).replace({np.nan: None}).to_dict()
            except Exception:
                pass

            return {
                "message": "Importation réussie",
                "logs": self.log,
                "shape": self.df.shape,
                "columns": list(self.df.columns),
                "preview": self.df.head(10).replace({np.nan: None}).to_dict(orient='records'),
                "pca_data": pca_data,
                "summary_stats": summary_stats
            }
        else:
            return {"error": f"Fichier non trouvé: {self.input_path}"}

    def _get_quick_projection(self, df):
        """Génère une projection PCA rapide pour la visualisation initiale"""
        try:
            # On prend un échantillon si c'est trop gros pour la rapidité
            n_samples = min(1000, len(df))
            df_sample = df.sample(n=n_samples, random_state=42)
            
            # Sélection des colonnes numériques (PCA ne fonctionne que sur du numérique)
            num_df = df_sample.select_dtypes(include=[np.number])
            
            # On a besoin d'au moins 2 colonnes numériques pour une PCA 2D
            if num_df.shape[1] < 2:
                return None
                
            # Imputation rapide des NaNs par la médiane (SimpleImputer)
            imputer = SimpleImputer(strategy='median')
            X = imputer.fit_transform(num_df)
            
            # Standardisation (StandardScaler) - crucial pour PCA
            scaler = StandardScaler()
            X_scaled = scaler.fit_transform(X)
            
            # PCA 2D
            pca = PCA(n_components=2)
            X_pca = pca.fit_transform(X_scaled)
            
            return X_pca.tolist()
        except Exception as e:
            print(f"Erreur lors de la projection rapide: {str(e)}")
            return None

    def load_data(self):
        if os.path.exists(self.input_path):
            self.df = pd.read_csv(self.input_path)
            self.log.append(f"Chargement des données depuis {self.input_path}")
            return True
        else:
            self.log.append(f"Erreur: Le fichier {self.input_path} n'existe pas.")
            return False

    def clean_data(self):
        """
        Étape 3: Nettoyage
        a. Traitez les valeurs manquantes et les erreurs.
        b. Normalisez ou standardisez les données si nécessaire.
        c. Documentez les choix.
        """
        self.log = []
        if self.df is None:
            if not self.load_data():
                return {"error": "Impossible de charger les données"}

        initial_shape = self.df.shape
        self.log.append(f"Taille initiale du dataset: {initial_shape}")

        # a. Valeurs manquantes
        missing_report = self.df.isnull().sum()
        missing_cols = missing_report[missing_report > 0]
        self.log.append(f"Colonnes avec valeurs manquantes: {list(missing_cols.index)}")

        # Stratégie: Remplir les numériques par la médiane, les catégo par le mode
        num_cols = self.df.select_dtypes(include=[np.number]).columns
        cat_cols = self.df.select_dtypes(exclude=[np.number]).columns

        if len(missing_cols) > 0:
            # Imputer numeric
            imputer_num = SimpleImputer(strategy='median')
            self.df[num_cols] = imputer_num.fit_transform(self.df[num_cols])
            self.log.append("Imputation des valeurs numériques manquantes par la médiane.")

            # Imputer categorical
            imputer_cat = SimpleImputer(strategy='most_frequent')
            self.df[cat_cols] = imputer_cat.fit_transform(self.df[cat_cols])
            self.log.append("Imputation des valeurs catégorielles manquantes par la valeur la plus fréquente.")
        
        # Suppression des lignes avec des valeurs invalides ("inconnue", "???")
        invalid_values = ['inconnue', '???']
        total_invalid_removed = 0
        
        for val in invalid_values:
            val_mask = self.df.astype(str).apply(lambda x: x.str.lower() == val.lower()).any(axis=1)
            val_count = val_mask.sum()
            if val_count > 0:
                self.df = self.df[~val_mask]
                self.log.append(f"Suppression de {val_count} lignes contenant la valeur '{val}'.")
                total_invalid_removed += val_count

        # Suppression des doublons
        duplicates = self.df.duplicated().sum()
        if duplicates > 0:
            self.df.drop_duplicates(inplace=True)
            self.log.append(f"Suppression de {duplicates} doublons.")

        # Sauvegarde
        self.df.to_csv(self.output_path, index=False)
        self.log.append(f"Données nettoyées sauvegardées dans {self.output_path}")
        self.steps_completed["cleaning"] = True

        return {
            "message": "Nettoyage terminé avec succès.",
            "logs": self.log,
            "shape": self.df.shape,
            "columns": list(self.df.columns),
            "shape_before": initial_shape,
            "shape_after": self.df.shape,
            "missing_values_handled": len(missing_cols) > 0,
            "invalid_values_removed": int(total_invalid_removed),
            "duplicates_removed": int(duplicates),
            "preview": self.df.head(10).replace({np.nan: None}).to_dict(orient='records')
        }

    def select_features(self):
        """
        Étape 4: Sélection de Caractéristiques
        a. Identifiez les caractéristiques pertinentes.
        b. Forward Selection.
        c. Comparez les résultats.
        """
        self.log = []
        # On charge le dataset nettoyé (output du step précédent)
        if os.path.exists(self.output_path):
            self.df = pd.read_csv(self.output_path)
        elif self.df is None:
             if not self.load_data(): # Fallback to input if cleaned not found
                 return {"error": "Données non disponibles"}

        # Cible pour la sélection (ex: Prix_Final_MAD)
        target_col = 'Prix_Final_MAD'
        if target_col not in self.df.columns:
            return {"error": f"La colonne cible {target_col} est absente."}

        # Préparation: Ne garder que les numériques pour la sélection automatique simple
        numeric_df = self.df.select_dtypes(include=[np.number]).dropna()
        X = numeric_df.drop(columns=[target_col], errors='ignore')
        y = numeric_df[target_col]

        # b. Forward Selection
        self.log.append("Démarrage de la Forward Selection (SFS)...")
        # On limite à 5 features pour l'exemple et la performance
        sfs = SequentialFeatureSelector(LinearRegression(), n_features_to_select=5, direction='forward')
        sfs.fit(X, y)
        
        selected_features = list(X.columns[sfs.get_support()])
        self.log.append(f"Caractéristiques sélectionnées par SFS: {selected_features}")

        # c. Comparaison (Corrélation simple)
        correlations = numeric_df.corr()[target_col].abs().sort_values(ascending=False)
        top_corr_features = list(correlations.index[1:6]) # Exclure la cible elle-même
        self.log.append(f"Top 5 caractéristiques par corrélation: {top_corr_features}")
        self.steps_completed["selection"] = True

        return {
            "message": "Sélection des caractéristiques terminée.",
            "logs": self.log,
            "shape": self.df.shape,
            "columns": list(self.df.columns),
            "selected_features_sfs": selected_features,
            "top_correlation_features": top_corr_features,
            "common_features": list(set(selected_features) & set(top_corr_features)),
            "preview": self.df.head(10).replace({np.nan: None}).to_dict(orient='records')
        }

    def transform_data(self):
        """
        Étape 5: Transformations
        a. Encodage, Normalisation, Log.
        b. Expliquez pourquoi.
        """
        self.log = []
        if os.path.exists(self.output_path):
            self.df = pd.read_csv(self.output_path)
        elif self.df is None:
             self.load_data()

        df_transformed = self.df.copy()
        transformations_applied = []

        # a. Encodage (Label Encoding pour l'exemple, ou OneHot)
        cat_cols = df_transformed.select_dtypes(include=['object']).columns
        le = LabelEncoder()
        for col in cat_cols:
            df_transformed[col + '_Encoded'] = le.fit_transform(df_transformed[col].astype(str))
            transformations_applied.append(f"Encodage LabelEncoder appliqué sur {col}")

        # b. Log transformation sur le Prix (si skewness élevée, souvent le cas pour les prix)
        if 'Prix_Final_MAD' in df_transformed.columns:
            # On évite log(0)
            df_transformed['Log_Prix_Calculated'] = np.log1p(df_transformed['Prix_Final_MAD'])
            transformations_applied.append("Transformation Logarithmique appliquée sur Prix_Final_MAD (réduction de l'asymétrie)")

        # c. Normalisation (MinMax) sur les numériques
        num_cols = df_transformed.select_dtypes(include=[np.number]).columns
        # Exclure les target et IDs si nécessaire
        cols_to_norm = [c for c in num_cols if c not in ['Match_ID', 'Prix_Final_MAD', 'Log_Prix_Calculated']]
        
        scaler = MinMaxScaler()
        df_transformed[cols_to_norm] = scaler.fit_transform(df_transformed[cols_to_norm])
        transformations_applied.append(f"Normalisation MinMax appliquée sur {len(cols_to_norm)} colonnes.")

        # Sauvegarde d'un dataset transformé intermédiaire si besoin, ou juste retour
        # Pour l'instant on ne l'écrase pas le FULL_CLEANED, on garde en mémoire ou on retourne un aperçu
        self.steps_completed["transformation"] = True
        
        return {
            "message": "Transformations appliquées.",
            "logs": self.log,
            "transformations": transformations_applied,
            "preview": df_transformed.head(10).replace({np.nan: None}).to_dict(orient='records'),
            "preview_transformed": df_transformed.head(10).replace({np.nan: None}).to_dict(orient='records')
        }

    def reduce_dimensions(self):
        """
        Étape 6: Réduction de Dimensionnalité
        a. PCA, LLE, t-SNE.
        b. Visualisation.
        """
        self.log = []
        if os.path.exists(self.output_path):
            self.df = pd.read_csv(self.output_path)
        elif self.df is None:
             self.load_data()

        # Préparation: Uniquement numérique, sans NaN
        df_num = self.df.select_dtypes(include=[np.number]).dropna()
        # Drop ID et Target
        X = df_num.drop(columns=['Match_ID', 'Prix_Final_MAD'], errors='ignore')
        
        # Standardisation avant réduction (important pour PCA)
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(X)

        results = {}

        # PCA
        try:
            pca = PCA(n_components=2)
            X_pca = pca.fit_transform(X_scaled)
            results['PCA'] = X_pca.tolist()
            explained_var = pca.explained_variance_ratio_.tolist()
            self.log.append(f"PCA effectuée. Variance expliquée: {explained_var}")
        except Exception as e:
            self.log.append(f"Erreur PCA: {str(e)}")

        # t-SNE (peut être lent, on prend un échantillon si trop gros)
        try:
            n_samples = min(500, len(X_scaled))
            X_sample = X_scaled[:n_samples]
            tsne = TSNE(n_components=2, perplexity=min(30, n_samples-1), random_state=42)
            X_tsne = tsne.fit_transform(X_sample)
            results['t-SNE'] = X_tsne.tolist()
            self.log.append(f"t-SNE effectuée sur {n_samples} échantillons.")
        except Exception as e:
            self.log.append(f"Erreur t-SNE: {str(e)}")

        self.steps_completed["reduction"] = True
        return {
            "message": "Réduction de dimensionnalité terminée.",
            "logs": self.log,
            "pca_data": results.get('PCA'),
            "tsne_data": results.get('t-SNE'),
            "variance_ratio": explained_var if 'PCA' in results else []
        }

    def train_model(self, model_type="RandomForest"):
        """
        Tâche 7: Entraînement de modèles pour la prédiction des prix.
        Supporte RandomForest (RF) et GradientBoosting (GB).
        """
        try:
            self.log = []

            # ===== Chargement =====
            if os.path.exists(self.output_path):
                self.df = pd.read_csv(self.output_path)
            elif self.df is None:
                if not self.load_data():
                    return {"error": "Impossible de charger les données pour l'entraînement."}

            df_train = self.df.copy()
            self.log.append(f"Dataset chargé : {df_train.shape[0]} lignes")

            # ===== Encodage métier =====
            if 'Categorie' in df_train.columns:
                cat_map = {'Cat 1': 3, 'Cat 2': 2, 'Cat 3': 1}
                df_train['Categorie_Num'] = (
                    df_train['Categorie']
                    .map(cat_map)
                    .fillna(1)
                    .astype(int)
                )
                self.log.append("Encodage ordinal de Categorie appliqué.")

            # ===== Sélection numérique =====
            df_num = df_train.select_dtypes(include=[np.number])
            target_col = 'Prix_Final_MAD'

            if target_col not in df_num.columns:
                return {"error": f"La colonne cible {target_col} est absente."}

            # ===== Imputation (au lieu de dropna) =====
            from sklearn.impute import SimpleImputer
            imputer = SimpleImputer(strategy="median")
            df_num[:] = imputer.fit_transform(df_num)
            self.log.append("Imputation par médiane appliquée.")

            # ===== Features / Target =====
            X = df_num.drop(columns=['Match_ID', target_col], errors='ignore')
            y = np.log1p(df_num[target_col])  # transformation log

            self.features = X.columns.tolist()

            # ===== Split =====
            X_train, X_test, y_train, y_test = train_test_split(
                X, y, test_size=0.2, random_state=42
            )
            self.log.append(
                f"Split: {len(X_train)} train / {len(X_test)} test"
            )

            # ===== Sélection du modèle =====
            if model_type == "GradientBoosting":
                from sklearn.ensemble import GradientBoostingRegressor
                self.model = GradientBoostingRegressor(
                    n_estimators=300,
                    learning_rate=0.05,
                    max_depth=4,
                    subsample=0.85,
                    random_state=42
                )
                model_name = "GradientBoostingRegressor"
            else:
                self.model = RandomForestRegressor(
                    n_estimators=300,
                    max_depth=18,
                    min_samples_leaf=5,
                    random_state=42,
                    n_jobs=-1
                )
                model_name = "RandomForestRegressor"

            self.model = self.model  # just for clarity
            self.current_model_name = model_name
            self.model.fit(X_train, y_train)
            self.log.append(f"Modèle {model_name} entraîné.")

            # ===== Évaluation =====
            y_pred_log = self.model.predict(X_test)
            y_pred = np.expm1(y_pred_log)
            y_test_real = np.expm1(y_test)

            mae = mean_absolute_error(y_test_real, y_pred)
            r2 = r2_score(y_test_real, y_pred)

            self.log.append(f"Évaluation: MAE = {mae:.2f}, R2 = {r2:.2f}")

            # ===== Importance des variables =====
            importances = self.model.feature_importances_
            feature_importance = sorted(
                [
                    {"name": name, "importance": float(imp)}
                    for name, imp in zip(X.columns, importances)
                ],
                key=lambda x: x["importance"],
                reverse=True
            )[:5]

            self.steps_completed["modeling"] = True

            return {
                "message": f"Entraînement {model_name} terminé.",
                "logs": self.log,
                "metrics": {
                    "mae": float(mae),
                    "r2": float(r2)
                },
                "feature_importance": feature_importance,
                "model_type": model_name
            }

        except Exception as e:
            return {"error": f"Erreur lors de l'entraînement : {str(e)}"}


    def predict_price(self, input_data):
        """Prédit le prix d'un ticket basé sur les caractéristiques d'entrée"""
        try:
            if self.model is None:
                # Essayer de s'entraîner automatiquement si pas de modèle
                train_result = self.train_model()
                if "error" in train_result:
                    return train_result

            # Gérer la catégorie si elle est fournie en texte
            if 'Categorie' in input_data:
                cat_map = {'Cat 1': 3, 'Cat 2': 2, 'Cat 3': 1}
                input_data['Categorie_Num'] = cat_map.get(input_data['Categorie'], 1)

            # Créer un DataFrame avec une ligne pour la prédiction
            # On s'assure d'avoir toutes les features nécessaires, remplies par 0 si absentes
            input_df = pd.DataFrame([input_data])
            
            # Aligner les colonnes avec celles utilisées lors de l'entraînement
            for col in self.features:
                if col not in input_df.columns:
                    input_df[col] = 0
            
            # Réordonner les colonnes
            input_df = input_df[self.features]
            
            # Prédiction (avec inversion de la transformation log)
            prediction_log = self.model.predict(input_df)[0]
            prediction = np.expm1(prediction_log)
            
            return {
                "predicted_price": float(prediction),
                "model_used": self.current_model_name or "Unknown",
                "features_used": self.features,
                "input_received": input_data
            }
        except Exception as e:
            return {"error": f"Erreur de prédiction: {str(e)}"}
