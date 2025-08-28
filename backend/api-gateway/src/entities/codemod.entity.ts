import { Entity, Column, PrimaryGeneratedColumn, ManyToOne, JoinColumn, OneToMany } from 'typeorm';
import { Project } from './project.entity';
import { Patch } from './patch.entity';

@Entity('codemods')
export class Codemod {
    @PrimaryGeneratedColumn('uuid')
    id: string;

    @Column({ name: 'project_id', type: 'uuid' })
    projectId: string;

    @Column({ type: 'text' })
    name: string;

    @Column({ type: 'text' })
    lang: string;

    @Column({ type: 'jsonb' })
    rule: Record<string, any>;

    @Column({ type: 'boolean' })
    deterministic: boolean;

    @Column({ type: 'jsonb' })
    meta: Record<string, any>;

    @ManyToOne(() => Project, project => project.plans)
    @JoinColumn({ name: 'project_id' })
    project: Project;

    @OneToMany(() => Patch, patch => patch.codemod)
    patches: Patch[];
}
